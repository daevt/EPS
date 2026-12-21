"""Registration (U1), MFA login (U2), sessions and logout (U3) — spec FR-001–FR-004, FR-008.

Security rules:
* Login failures are generic (``INVALID_CREDENTIALS``); only lockout is distinguishable
  (accepted trade-off AS-23).
* Password and MFA failures share one counter; ``LOGIN_LOCK_THRESHOLD`` consecutive failures
  lock the account for ``LOGIN_LOCK_MINUTES``.
* Failure bookkeeping is committed *before* the error is raised so it is never rolled back.
* Tokens are random; only their SHA-256 hashes are stored.
"""

import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import clock, security
from app.core.errors import BadRequest, Conflict, DomainError, Locked, Unauthorized
from app.db import transaction
from app.modules.audit import service as audit
from app.modules.auth import mfa, passwords, repository
from app.modules.auth.models import LoginChallenge, MfaMethod, UserSession
from app.modules.users import service as users
from app.modules.users.models import User

ENROLLMENT_TTL = timedelta(minutes=15)
CHALLENGE_TTL = timedelta(minutes=5)
MAX_CHALLENGE_ATTEMPTS = 5


@dataclass(frozen=True)
class EnrollmentStarted:
    enrollment_token: str
    otpauth_uri: str
    qr_svg: str
    expires_at: datetime


@dataclass(frozen=True)
class ChallengeIssued:
    challenge_token: str
    expires_at: datetime


@dataclass(frozen=True)
class LoginResult:
    user: User
    session: UserSession
    session_token: str
    csrf_token: str


@dataclass(frozen=True)
class ResolvedSession:
    user: User
    session: UserSession


# ----------------------------------------------------------------------------- U1 Register

def _issue_enrollment(session: Session, user: User, method: MfaMethod | None) -> EnrollmentStarted:
    secret = mfa.generate_secret()
    token = security.new_token()
    expires = clock.now() + ENROLLMENT_TTL
    if method is None:
        method = MfaMethod(user_id=user.id, type="TOTP", status="PENDING",
                           secret_encrypted=b"")
        session.add(method)
    method.secret_encrypted = mfa.encrypt_secret(secret)
    method.status = "PENDING"
    method.enrollment_token_hash = security.sha256_hex(token)
    method.enrollment_expires_at = expires
    method.last_used_step = None
    method.confirmed_at = None
    session.flush()
    uri = mfa.provisioning_uri(secret, user.login_identifier)
    return EnrollmentStarted(token, uri, mfa.qr_svg(uri), expires)


def register_start(
    session: Session, *, login_identifier: str, display_name: str, password: str
) -> EnrollmentStarted:
    """Create an inactive ordinary account and start TOTP enrollment (U1 step 1).

    An identifier whose earlier registration was never completed and whose enrollment has
    expired may register again (U1-AC6 "enrollment may be restarted"); any other existing
    account makes the identifier unavailable.
    """
    password_hash = passwords.hash_password(password)
    try:
        with transaction(session):
            existing = users.get_by_login(session, login_identifier)
            if existing is not None:
                method = repository.mfa_for_user(session, existing.id, lock=True)
                restartable = (
                    existing.status == "PENDING_MFA_ENROLLMENT"
                    and method is not None
                    and method.enrollment_expires_at is not None
                    and method.enrollment_expires_at < clock.now()
                )
                if not restartable:
                    raise Conflict("IDENTIFIER_UNAVAILABLE",
                                   "This login identifier cannot be registered")
                existing.display_name = display_name.strip()
                existing.password_hash = password_hash
                user = existing
            else:
                user = users.create_pending_user(
                    session, login_identifier=login_identifier, display_name=display_name,
                    password_hash=password_hash,
                )
                method = None
            started = _issue_enrollment(session, user, method)
            audit.record(session, actor_type="GUEST", actor_id=user.id,
                         event_type="ACCOUNT_REGISTERED", entity_type="user",
                         entity_id=user.id, new_state=user.status)
            return started
    except IntegrityError as exc:  # concurrent registration of the same identifier
        raise Conflict("IDENTIFIER_UNAVAILABLE",
                       "This login identifier cannot be registered") from exc


def register_verify(session: Session, *, enrollment_token: str, code: str) -> User:
    """Complete enrollment (U1 step 2): activates the account; creates no session."""
    with transaction(session):
        method = repository.mfa_by_enrollment_hash(session, security.sha256_hex(enrollment_token))
        if method is None or method.status != "PENDING":
            raise BadRequest("Enrollment is invalid", code="ENROLLMENT_INVALID")
        if method.enrollment_expires_at is None or method.enrollment_expires_at < clock.now():
            raise BadRequest("Enrollment has expired; register again", code="ENROLLMENT_EXPIRED")
        step = mfa.verify(mfa.decrypt_secret(method.secret_encrypted), code, None)
        if step is None:
            raise BadRequest("The verification code is invalid", code="MFA_INVALID")
        user = users.get_for_update(session, method.user_id)
        assert user is not None
        method.status = "ACTIVE"
        method.confirmed_at = clock.now()
        method.last_used_step = step
        method.enrollment_token_hash = None
        method.enrollment_expires_at = None
        previous = user.status
        users.activate(session, user)
        audit.record(session, actor_type="USER", actor_id=user.id, event_type="MFA_ENROLLED",
                     entity_type="user", entity_id=user.id, previous_state=previous,
                     new_state=user.status)
        return user


# ----------------------------------------------------------------------------- U2 Login

def _clear_expired_lock(user: User) -> None:
    if user.locked_until is not None and user.locked_until <= clock.now():
        user.locked_until = None
        user.failed_login_count = 0


def _register_failure(session: Session, user: User, stage: str) -> None:
    settings = get_settings()
    user.failed_login_count += 1
    audit.record(session, actor_type="USER", actor_id=user.id, event_type="LOGIN_FAILED",
                 entity_type="user", entity_id=user.id, details={"stage": stage})
    if user.failed_login_count >= settings.LOGIN_LOCK_THRESHOLD:
        user.locked_until = clock.now() + timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
        user.failed_login_count = 0
        audit.record(session, actor_type="SYSTEM", event_type="ACCOUNT_LOCKED",
                     entity_type="user", entity_id=user.id,
                     reason=f"{settings.LOGIN_LOCK_THRESHOLD} consecutive failed logins")
    session.flush()


def _invalid_credentials() -> Unauthorized:
    return Unauthorized("Invalid login identifier or password", code="INVALID_CREDENTIALS")


def _account_locked() -> Locked:
    return Locked("Account temporarily locked after repeated failures", code="ACCOUNT_LOCKED")


def login_password(session: Session, *, login_identifier: str, password: str) -> ChallengeIssued:
    """U2 step 1: verify the password and issue a short-lived MFA challenge."""
    with transaction(session):
        found = users.get_by_login(session, login_identifier)
        user = users.get_for_update(session, found.id) if found else None
        if user is None:
            passwords.burn_verification_time(password)
            audit.record(session, actor_type="GUEST", event_type="LOGIN_FAILED",
                         details={"stage": "password", "reason": "unknown_identifier"})
            failure: DomainError | None = _invalid_credentials()
        else:
            _clear_expired_lock(user)
            if user.locked_until is not None:
                failure = _account_locked()
            elif user.status != "ACTIVE" or not passwords.verify_password(
                user.password_hash, password
            ):
                _register_failure(session, user, "password")
                failure = _account_locked() if user.locked_until else _invalid_credentials()
            else:
                failure = None
                token = security.new_token()
                expires = clock.now() + CHALLENGE_TTL
                repository.add(session, LoginChallenge(
                    user_id=user.id, token_hash=security.sha256_hex(token), expires_at=expires,
                ))
    if failure is not None:
        raise failure
    return ChallengeIssued(token, expires)


def login_mfa(session: Session, *, challenge_token: str, code: str) -> LoginResult:
    """U2 step 2: verify TOTP for a valid challenge and create a role-scoped session."""
    settings = get_settings()
    failure: DomainError | None = None
    with transaction(session):
        challenge = repository.challenge_by_hash(session, security.sha256_hex(challenge_token))
        now = clock.now()
        if challenge is None or challenge.consumed_at is not None or challenge.expires_at <= now:
            failure = Unauthorized("The login challenge is invalid or expired",
                                   code="CHALLENGE_INVALID")
        else:
            user = users.get_for_update(session, challenge.user_id)
            assert user is not None
            _clear_expired_lock(user)
            challenge.attempts += 1
            method = repository.mfa_for_user(session, user.id, lock=True)
            if user.locked_until is not None:
                challenge.consumed_at = now
                failure = _account_locked()
            elif user.status != "ACTIVE" or method is None or method.status != "ACTIVE":
                challenge.consumed_at = now
                failure = _invalid_credentials()
            else:
                step = mfa.verify(mfa.decrypt_secret(method.secret_encrypted), code,
                                  method.last_used_step)
                if step is None:
                    _register_failure(session, user, "mfa")
                    if challenge.attempts >= MAX_CHALLENGE_ATTEMPTS or user.locked_until:
                        challenge.consumed_at = now
                    failure = (_account_locked() if user.locked_until else
                               Unauthorized("The verification code is invalid",
                                            code="MFA_INVALID"))
                else:
                    method.last_used_step = step
                    challenge.consumed_at = now
                    user.failed_login_count = 0
                    user.locked_until = None
                    token, csrf = security.new_token(), security.new_token()
                    user_session = repository.add(session, UserSession(
                        user_id=user.id,
                        token_hash=security.sha256_hex(token),
                        csrf_token_hash=security.sha256_hex(csrf),
                        last_seen_at=now,
                        expires_at=now + timedelta(hours=settings.SESSION_ABSOLUTE_HOURS),
                    ))
                    audit.record(session, actor_type="ADMIN" if users.is_admin(user) else "USER",
                                 actor_id=user.id, event_type="LOGIN_SUCCEEDED",
                                 entity_type="session", entity_id=user_session.id)
                    result = LoginResult(user, user_session, token, csrf)
    if failure is not None:
        raise failure
    return result


# ----------------------------------------------------------------------------- Sessions / U3

def resolve_session(session: Session, token: str | None) -> ResolvedSession | None:
    """Return the active session for ``token`` (idle and absolute expiry enforced)."""
    if not token:
        return None
    settings = get_settings()
    with transaction(session):
        user_session = repository.session_by_hash(session, security.sha256_hex(token))
        now = clock.now()
        if user_session is None or user_session.revoked_at is not None:
            return None
        idle_limit = user_session.last_seen_at + timedelta(minutes=settings.SESSION_IDLE_MINUTES)
        if user_session.expires_at <= now or idle_limit <= now:
            return None
        user = users.get(session, user_session.user_id)
        if user is None or user.status != "ACTIVE":
            return None
        user_session.last_seen_at = now
        return ResolvedSession(user, user_session)


def csrf_matches(user_session: UserSession, csrf_header: str | None) -> bool:
    """Double-submit check: the header must carry the token issued with this session."""
    if not csrf_header:
        return False
    return hmac.compare_digest(security.sha256_hex(csrf_header), user_session.csrf_token_hash)


def logout(session: Session, token: str | None) -> None:
    """Revoke the session. Missing, expired or already revoked sessions are a no-op (U3-AC2)."""
    if not token:
        return
    with transaction(session):
        user_session = repository.session_by_hash(session, security.sha256_hex(token))
        if user_session is None or user_session.revoked_at is not None:
            return
        user_session.revoked_at = clock.now()
        user = users.get(session, user_session.user_id)
        audit.record(session, actor_type="ADMIN" if user and users.is_admin(user) else "USER",
                     actor_id=user_session.user_id, event_type="LOGOUT",
                     entity_type="session", entity_id=user_session.id)


def profile(session: Session, user_id) -> dict:
    """Data for ``GET /auth/me`` and the login response."""
    user = users.get(session, user_id)
    if user is None:
        raise Unauthorized("Authentication required", code="UNAUTHENTICATED")
    dest = users.payout_destination(session, user.id)
    return {
        "id": user.id,
        "login_identifier": user.login_identifier,
        "display_name": user.display_name,
        "role": user.role,
        "permissions": sorted(users.permissions(session, user)),
        "payout_destination": dest.account_ref if dest else None,
    }


def revoke_all_sessions(session: Session, user_id) -> int:
    return repository.revoke_all_sessions(session, user_id, clock.now())


def start_reenrollment(session: Session, user: User) -> EnrollmentStarted:
    """Operator MFA reset for an ordinary account (FR-002, used by the CLI)."""
    method = repository.mfa_for_user(session, user.id, lock=True)
    user.status = "PENDING_MFA_ENROLLMENT"
    return _issue_enrollment(session, user, method)


def provision_active_totp(session: Session, user: User) -> tuple[str, str]:
    """Create or replace an ACTIVE TOTP factor (pre-provisioned Admin). Returns secret, URI."""
    method = repository.mfa_for_user(session, user.id, lock=True)
    secret = mfa.generate_secret()
    if method is None:
        method = MfaMethod(user_id=user.id, type="TOTP", status="ACTIVE",
                           secret_encrypted=b"")
        session.add(method)
    method.secret_encrypted = mfa.encrypt_secret(secret)
    method.status = "ACTIVE"
    method.confirmed_at = clock.now()
    method.last_used_step = None
    method.enrollment_token_hash = None
    method.enrollment_expires_at = None
    session.flush()
    return secret, mfa.provisioning_uri(secret, user.login_identifier)
