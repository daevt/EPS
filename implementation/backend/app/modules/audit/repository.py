"""Read-only audit trail queries (T119; spec FR-072, A4). There is no update or delete
function anywhere: audit rows are append-only (triggers from migration 0001)."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditLog

MAX_LIMIT = 200


def page(session: Session, *, escrow_id: uuid.UUID | None = None,
         occurred_from: datetime | None = None, occurred_to: datetime | None = None,
         event_type: str | None = None, after_id: int | None = None,
         limit: int = 50) -> tuple[list[AuditLog], int | None]:
    """Events in append order (``id`` ascending), keyset-paginated on ``id``.

    Returns (rows, next_cursor_id) where next_cursor_id is None on the last page.
    """
    limit = max(1, min(limit, MAX_LIMIT))
    stmt = select(AuditLog).order_by(AuditLog.id).limit(limit + 1)
    if escrow_id is not None:
        stmt = stmt.where(AuditLog.escrow_id == escrow_id)
    if occurred_from is not None:
        stmt = stmt.where(AuditLog.occurred_at >= occurred_from)
    if occurred_to is not None:
        stmt = stmt.where(AuditLog.occurred_at < occurred_to)
    if event_type:
        stmt = stmt.where(AuditLog.event_type == event_type)
    if after_id is not None:
        stmt = stmt.where(AuditLog.id > after_id)
    rows = list(session.execute(stmt).scalars())
    if len(rows) > limit:
        return rows[:limit], rows[limit - 1].id
    return rows, None
