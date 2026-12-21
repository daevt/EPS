"""Account lifecycle (T028). Never commits; callers own the transaction."""

import secrets
import uuid

from sqlalchemy.orm import Session

from app.core import clock
from app.modules.users import repository
from app.modules.users.models import PERMISSIONS, PayoutDestination, User

ACCOUNT_REF_PREFIX = "SIM-BANK-"


def get(session: Session, user_id: uuid.UUID) -> User | None:
    return repository.get(session, user_id)


def get_for_update(session: Session, user_id: uuid.UUID) -> User | None:
    return repository.get_for_update(session, user_id)


def get_by_login(session: Session, login_identifier: str) -> User | None:
    return repository.get_by_login(session, login_identifier)


def create_pending_user(
    session: Session, *, login_identifier: str, display_name: str, password_hash: str
) -> User:
    """Public registration path: always an ordinary USER (spec FR-004)."""
    return repository.add(
        session,
        User(
            login_identifier=login_identifier.strip().lower(),
            display_name=display_name.strip(),
            password_hash=password_hash,
            role="USER",
            status="PENDING_MFA_ENROLLMENT",
        ),
    )


def create_admin(
    session: Session, *, login_identifier: str, display_name: str, password_hash: str
) -> User:
    """Operator provisioning only (CLI). Admins are created already ACTIVE."""
    return repository.add(
        session,
        User(
            login_identifier=login_identifier.strip().lower(),
            display_name=display_name.strip(),
            password_hash=password_hash,
            role="ADMIN",
            status="ACTIVE",
            activated_at=clock.now(),
        ),
    )


def _new_account_ref(session: Session) -> str:
    for _ in range(10):
        ref = ACCOUNT_REF_PREFIX + f"{secrets.randbelow(10**12):012d}"
        if not repository.account_ref_exists(session, ref):
            return ref
    raise RuntimeError("could not allocate a unique simulated account reference")


def activate(session: Session, user: User) -> PayoutDestination | None:
    """Activate an ordinary account and generate its simulated payout destination (FR-007).

    Idempotent for the destination: an existing destination is kept unchanged.
    Admin accounts never receive a destination (they cannot be escrow parties, ACT-6).
    """
    user.status = "ACTIVE"
    user.activated_at = user.activated_at or clock.now()
    session.flush()
    if user.role != "USER":
        return None
    existing = repository.payout_destination_of(session, user.id)
    if existing is not None:
        return existing
    return repository.add_payout_destination(
        session, PayoutDestination(user_id=user.id, account_ref=_new_account_ref(session))
    )


def payout_destination(session: Session, user_id: uuid.UUID) -> PayoutDestination | None:
    return repository.payout_destination_of(session, user_id)


def is_admin(user: User) -> bool:
    return user.role == "ADMIN"


def permissions(session: Session, user: User) -> frozenset[str]:
    if not is_admin(user):
        return frozenset()
    return frozenset(repository.permissions_of(session, user.id))


def has_permission(session: Session, user: User, permission: str) -> bool:
    return permission in permissions(session, user)


def grant_permissions(session: Session, user: User, perms: list[str] | tuple[str, ...]) -> None:
    if not is_admin(user):
        raise ValueError("permissions can only be granted to ADMIN accounts")
    for perm in perms:
        if perm not in PERMISSIONS:
            raise ValueError(f"unknown permission {perm!r}")
        repository.add_permission(session, user.id, perm)
