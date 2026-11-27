"""Audit recording — always inside the caller's transaction (data-model.md §8.1 step 6)."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core import clock
from app.core.request_context import get_correlation_id
from app.modules.audit import repository
from app.modules.audit.models import ACTOR_TYPES, AuditLog
from app.modules.audit.sanitizer import sanitize


def record(
    session: Session,
    *,
    actor_type: str,
    event_type: str,
    actor_id: str | uuid.UUID | None = None,
    escrow_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: str | uuid.UUID | None = None,
    previous_state: str | None = None,
    new_state: str | None = None,
    reason: str | None = None,
    correlation_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append one audit event. Never commits; the caller's transaction decides."""
    if actor_type not in ACTOR_TYPES:
        raise ValueError(f"unknown actor_type {actor_type!r}")
    entry = AuditLog(
        occurred_at=clock.now(),
        actor_type=actor_type,
        actor_id=str(actor_id) if actor_id is not None else None,
        event_type=event_type,
        escrow_id=escrow_id,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        previous_state=previous_state,
        new_state=new_state,
        reason=reason,
        correlation_id=correlation_id or get_correlation_id(),
        details=sanitize(details or {}),
    )
    session.add(entry)
    session.flush()
    return entry


def page(session: Session, **filters: Any):
    """Read-only, keyset-paginated audit query (A4). See ``repository.page``."""
    return repository.page(session, **filters)
