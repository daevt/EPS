"""Pessimistic row locking used by every state-changing command (data-model.md §8.1).

Lock order is fixed to prevent deadlock cycles:

    escrows -> payment_attempts -> refund_proposals -> disputes

Every command and every provider confirmation locks the escrow row first, then any child
rows it needs, in that order.
"""

from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.errors import NotFound


def lock_row[T](session: Session, model: type[T], row_id: UUID) -> T:
    """``SELECT … FOR UPDATE`` the row and refresh it from the database.

    Raises ``NotFound`` if the row does not exist.
    """
    stmt = (
        select(model)
        .where(model.id == row_id)  # type: ignore[attr-defined]
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    obj = session.execute(stmt).scalar_one_or_none()
    if obj is None:
        raise NotFound(f"{model.__name__} not found")
    return obj


def lock_escrow_row(session: Session, escrow_id: UUID) -> None:
    """Take the escrow row lock by id without loading the ORM object.

    Used by modules that must respect the lock order (escrow first) but cannot import the
    escrow module (payments dispatch/sweeper). Raises ``NotFound`` if absent.
    """
    row = session.execute(
        text("SELECT id FROM escrows WHERE id = :id FOR UPDATE"), {"id": escrow_id}
    ).first()
    if row is None:
        raise NotFound("escrow not found")
