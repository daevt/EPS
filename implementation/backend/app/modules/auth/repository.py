"""Data access for authentication tables."""

import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.modules.auth.models import LoginChallenge, MfaMethod, UserSession


def _locked(stmt):
    return stmt.with_for_update().execution_options(populate_existing=True)


def mfa_for_user(session: Session, user_id: uuid.UUID, *, lock: bool = False) -> MfaMethod | None:
    stmt = select(MfaMethod).where(MfaMethod.user_id == user_id)
    return session.execute(_locked(stmt) if lock else stmt).scalar_one_or_none()


def mfa_by_enrollment_hash(session: Session, token_hash: str) -> MfaMethod | None:
    stmt = select(MfaMethod).where(MfaMethod.enrollment_token_hash == token_hash)
    return session.execute(_locked(stmt)).scalar_one_or_none()


def challenge_by_hash(session: Session, token_hash: str) -> LoginChallenge | None:
    stmt = select(LoginChallenge).where(LoginChallenge.token_hash == token_hash)
    return session.execute(_locked(stmt)).scalar_one_or_none()


def session_by_hash(session: Session, token_hash: str) -> UserSession | None:
    stmt = select(UserSession).where(UserSession.token_hash == token_hash)
    return session.execute(stmt).scalar_one_or_none()


def add(session: Session, obj):
    session.add(obj)
    session.flush()
    return obj


def revoke_all_sessions(session: Session, user_id: uuid.UUID, at) -> int:
    result = session.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=at)
    )
    return result.rowcount or 0
