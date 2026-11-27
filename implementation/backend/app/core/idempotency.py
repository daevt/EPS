"""Idempotency for mutating requests (research.md R6, spec FR-028, AS-12).

Usage inside a command (one transaction):

    ctx = IdempotencyContext.build("USER", user.id, "escrow.create", key, payload)
    result = run_idempotent(session, ctx, lambda: (201, body, escrow.id))

* Same key + same request hash  -> stored response replayed (``replayed=True``).
* Same key + different request  -> ``Conflict("IDEMPOTENCY_KEY_REUSED")``.
* Concurrent duplicates         -> the second insert waits on the unique index until the
                                   first commits, then replays its stored response.
* A failed operation rolls back together with its idempotency record, so the client may
  retry the same key after correcting the cause.
"""

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import Header
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, ValidationFailed
from app.core.idempotency_models import IdempotencyRecord
from app.core.security import sha256_hex
from app.db import transaction

REPLAY_HEADER = "Idempotent-Replayed"
MIN_KEY_LENGTH = 8
MAX_KEY_LENGTH = 128


def request_hash(payload: Any) -> str:
    """Stable SHA-256 of a JSON-serializable request description."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return sha256_hex(canonical)


@dataclass(frozen=True)
class IdempotencyContext:
    actor_type: str
    actor_id: uuid.UUID
    scope: str
    key: str
    request_hash: str

    @classmethod
    def build(
        cls, actor_type: str, actor_id: uuid.UUID, scope: str, key: str, payload: Any
    ) -> "IdempotencyContext":
        return cls(actor_type, actor_id, scope, key, request_hash(payload))


@dataclass(frozen=True)
class IdempotentResult:
    status: int
    body: Any
    resource_id: uuid.UUID | None
    replayed: bool

    def to_response(self) -> JSONResponse:
        headers = {REPLAY_HEADER: "true"} if self.replayed else None
        return JSONResponse(self.body, status_code=self.status, headers=headers)


def require_idempotency_key(
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> str:
    """FastAPI dependency: the header is mandatory on every mutating request."""
    if idempotency_key is None:
        raise ValidationFailed("Idempotency-Key header is required",
                               code="IDEMPOTENCY_KEY_REQUIRED")
    if not MIN_KEY_LENGTH <= len(idempotency_key) <= MAX_KEY_LENGTH:
        raise ValidationFailed(
            f"Idempotency-Key must be {MIN_KEY_LENGTH}-{MAX_KEY_LENGTH} characters",
            code="IDEMPOTENCY_KEY_INVALID",
        )
    return idempotency_key


def _claim(session: Session, ctx: IdempotencyContext) -> IdempotentResult | None:
    """Insert the record or return the stored result for an existing one."""
    stmt = (
        insert(IdempotencyRecord)
        .values(
            id=uuid.uuid4(),
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            scope=ctx.scope,
            key=ctx.key,
            request_hash=ctx.request_hash,
            response_status=0,
            response_body={},
            created_at=clock.now(),
        )
        .on_conflict_do_nothing(constraint="uq_idempotency_records_actor_scope_key")
        .returning(IdempotencyRecord.id)
    )
    inserted = session.execute(stmt).scalar_one_or_none()
    if inserted is not None:
        return None
    existing = session.execute(
        select(IdempotencyRecord).where(
            IdempotencyRecord.actor_type == ctx.actor_type,
            IdempotencyRecord.actor_id == ctx.actor_id,
            IdempotencyRecord.scope == ctx.scope,
            IdempotencyRecord.key == ctx.key,
        )
    ).scalar_one()
    if existing.request_hash != ctx.request_hash:
        raise Conflict("IDEMPOTENCY_KEY_REUSED",
                       "Idempotency-Key was already used for a different request")
    return IdempotentResult(existing.response_status, existing.response_body,
                            existing.resource_id, replayed=True)


def _complete(session: Session, ctx: IdempotencyContext, status: int, body: Any,
              resource_id: uuid.UUID | None) -> None:
    record = session.execute(
        select(IdempotencyRecord).where(
            IdempotencyRecord.actor_type == ctx.actor_type,
            IdempotencyRecord.actor_id == ctx.actor_id,
            IdempotencyRecord.scope == ctx.scope,
            IdempotencyRecord.key == ctx.key,
        )
    ).scalar_one()
    record.response_status = status
    record.response_body = json.loads(json.dumps(body, default=str))
    record.resource_id = resource_id
    session.flush()


def run_idempotent(
    session: Session,
    ctx: IdempotencyContext,
    operation: Callable[[], tuple[int, Any, uuid.UUID | None]],
) -> IdempotentResult:
    """Run ``operation`` exactly once per (actor, scope, key) inside one transaction."""
    with transaction(session):
        stored = _claim(session, ctx)
        if stored is not None:
            return stored
        status, body, resource_id = operation()
        _complete(session, ctx, status, body, resource_id)
        return IdempotentResult(status, body, resource_id, replayed=False)
