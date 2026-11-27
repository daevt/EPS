"""Notification service — rows are created inside the caller's transaction (research.md R12)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import NotFound
from app.modules.notifications.models import NOTIFICATION_TYPES, Notification


def create(
    session: Session,
    *,
    recipient_id: uuid.UUID,
    type: str,  # noqa: A002 - mirrors the column name
    message: str,
    escrow_id: uuid.UUID | None = None,
) -> Notification:
    if type not in NOTIFICATION_TYPES:
        raise ValueError(f"unknown notification type {type!r}")
    note = Notification(
        recipient_id=recipient_id,
        escrow_id=escrow_id,
        type=type,
        message=message,
        created_at=clock.now(),
    )
    session.add(note)
    session.flush()
    return note


def list_for(session: Session, recipient_id: uuid.UUID, unread_only: bool = False,
             limit: int = 50) -> list[Notification]:
    stmt = select(Notification).where(Notification.recipient_id == recipient_id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    stmt = stmt.order_by(Notification.created_at.desc()).limit(limit)
    return list(session.execute(stmt).scalars())


def mark_read(session: Session, recipient_id: uuid.UUID, notification_id: uuid.UUID) -> None:
    """Idempotent. Another user's notification is reported as not found."""
    note = session.get(Notification, notification_id)
    if note is None or note.recipient_id != recipient_id:
        raise NotFound("Notification not found")
    if note.read_at is None:
        note.read_at = clock.now()
        session.flush()
