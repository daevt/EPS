"""Read-only delivery queries for escrow read models (no escrow import)."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.delivery.models import Delivery
from app.modules.evidence import queries as evidence_queries


def get_for_escrow(session: Session, escrow_id: uuid.UUID) -> Delivery | None:
    return session.execute(select(Delivery).where(Delivery.escrow_id == escrow_id)
                           ).scalar_one_or_none()


def delivery_out(session: Session, escrow_id: uuid.UUID) -> dict[str, Any] | None:
    d = get_for_escrow(session, escrow_id)
    if d is None:
        return None
    return {"id": d.id, "description": d.description, "recorded_at": d.recorded_at,
            "files": evidence_queries.files_for_delivery(session, d.id)}


def attachment_count(session: Session, escrow_id: uuid.UUID) -> int | None:
    """Number of delivery attachments, or None when no delivery exists."""
    d = get_for_escrow(session, escrow_id)
    return None if d is None else evidence_queries.count_for_delivery(session, d.id)
