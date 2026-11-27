"""A4 View Audit Trail read model (T119; spec FR-072, A4-AC1…AC4, FR-084).

Events are shown in append order with their correlation ids. Secrets never appear: details
are re-sanitized on the way out (defence in depth: they were sanitized when written), and
personal identifiers are masked — e-mail-like logins become ``b***@demo.local``.
"""

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.errors import Unavailable, ValidationFailed
from app.modules.audit import service as audit
from app.modules.audit.sanitizer import sanitize
from app.modules.escrow import service as escrow_service
from app.modules.users import service as users

_EMAIL = re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")


def mask_text(value: str) -> str:
    """Mask every e-mail address in ``value``: ``buyer@demo.local`` -> ``b***@demo.local``."""
    return _EMAIL.sub(lambda m: f"{m.group(1)}***@{m.group(2)}", value)


def _mask_deep(value: Any) -> Any:
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {k: _mask_deep(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask_deep(v) for v in value]
    return value


def _mask_identifier(login: str) -> str:
    masked = mask_text(login)
    return masked if masked != login else (login[:1] + "***" if login else "***")


def _actor_display(session: Session, actor_type: str, actor_id: str | None,
                   cache: dict[str, str]) -> str:
    if actor_id is None:
        return actor_type
    key = f"{actor_type}:{actor_id}"
    if key in cache:
        return cache[key]
    display = actor_type
    if actor_type in ("USER", "ADMIN"):
        try:
            user = users.get(session, uuid.UUID(actor_id))
        except ValueError:
            user = None
        display = f"{actor_type}:{_mask_identifier(user.login_identifier)}" if user else \
            f"{actor_type}:unknown"
    elif actor_type == "MERCHANT":
        display = f"MERCHANT:***{actor_id[-4:]}"
    elif actor_type == "PROVIDER":
        display = f"PROVIDER:{actor_id}"
    elif actor_type == "GUEST":
        display = f"GUEST:{_mask_identifier(actor_id)}"
    cache[key] = display
    return display


def _cursor(value: str | None) -> int | None:
    if value is None:
        return None
    if not value.isdigit():
        raise ValidationFailed("Invalid cursor", code="INVALID_CURSOR")
    return int(value)


def _aware(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo:
        return value
    return value.replace(tzinfo=UTC)


def events_page(session: Session, *, escrow_reference: str | None,
                occurred_from: datetime | None, occurred_to: datetime | None,
                event_type: str | None, cursor: str | None, limit: int) -> dict[str, Any]:
    occurred_from, occurred_to = _aware(occurred_from), _aware(occurred_to)
    if occurred_from and occurred_to and occurred_from >= occurred_to:
        raise ValidationFailed("'from' must be earlier than 'to'", code="INVALID_INTERVAL")
    after_id = _cursor(cursor)
    try:
        escrow_id = None
        if escrow_reference:
            escrow = escrow_service.by_reference(session, escrow_reference)
            if escrow is None:  # A4-AC4: no matches -> empty result
                return {"items": [], "next_cursor": None}
            escrow_id = escrow.id
        rows, next_id = audit.page(session, escrow_id=escrow_id, occurred_from=occurred_from,
                                   occurred_to=occurred_to, event_type=event_type,
                                   after_id=after_id, limit=limit)
        actors: dict[str, str] = {}
        references: dict[uuid.UUID, str] = {}
        items = []
        for row in rows:
            ref = None
            if row.escrow_id is not None:
                if row.escrow_id not in references:
                    escrow = escrow_service.get(session, row.escrow_id)
                    references[row.escrow_id] = escrow.reference if escrow else ""
                ref = references[row.escrow_id] or None
            items.append({
                "id": row.id,
                "occurred_at": row.occurred_at,
                "actor_type": row.actor_type,
                "actor_display": _actor_display(session, row.actor_type, row.actor_id, actors),
                "event_type": row.event_type,
                "escrow_reference": ref,
                "entity_type": row.entity_type,
                "previous_state": row.previous_state,
                "new_state": row.new_state,
                "reason": mask_text(row.reason) if row.reason else None,
                "correlation_id": row.correlation_id,
                "details": _mask_deep(sanitize(row.details or {})),
            })
    except OperationalError as exc:  # A4-AC4: unavailable is reported, never fabricated
        raise Unavailable("The audit trail is temporarily unavailable") from exc
    return {"items": items, "next_cursor": str(next_id) if next_id is not None else None}
