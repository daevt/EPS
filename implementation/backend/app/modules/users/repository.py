"""Data access for identity tables."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.users.models import AdminPermission, PayoutDestination, User


def get(session: Session, user_id: uuid.UUID) -> User | None:
    return session.get(User, user_id)


def get_for_update(session: Session, user_id: uuid.UUID) -> User | None:
    return session.execute(
        select(User).where(User.id == user_id).with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()


def get_by_login(session: Session, login_identifier: str) -> User | None:
    return session.execute(
        select(User).where(func.lower(User.login_identifier) == login_identifier.strip().lower())
    ).scalar_one_or_none()


def add(session: Session, user: User) -> User:
    session.add(user)
    session.flush()
    return user


def permissions_of(session: Session, user_id: uuid.UUID) -> set[str]:
    rows = session.execute(
        select(AdminPermission.permission).where(AdminPermission.user_id == user_id)
    )
    return set(rows.scalars())


def add_permission(session: Session, user_id: uuid.UUID, permission: str) -> None:
    if session.get(AdminPermission, (user_id, permission)) is None:
        session.add(AdminPermission(user_id=user_id, permission=permission))
        session.flush()


def payout_destination_of(session: Session, user_id: uuid.UUID) -> PayoutDestination | None:
    return session.execute(
        select(PayoutDestination).where(PayoutDestination.user_id == user_id)
    ).scalar_one_or_none()


def account_ref_exists(session: Session, account_ref: str) -> bool:
    return session.execute(
        select(PayoutDestination.id).where(PayoutDestination.account_ref == account_ref)
    ).first() is not None


def add_payout_destination(session: Session, dest: PayoutDestination) -> PayoutDestination:
    session.add(dest)
    session.flush()
    return dest
