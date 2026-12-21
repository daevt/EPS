"""Escrow data access incl. row locking and keyset pagination (T050)."""

import base64
import secrets
import string
import uuid
from datetime import datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import ValidationFailed
from app.core.locking import lock_row
from app.modules.escrow.models import Escrow, EscrowTerms

_REF_ALPHABET = string.ascii_uppercase + string.digits


def get(session: Session, escrow_id: uuid.UUID) -> Escrow | None:
    return session.get(Escrow, escrow_id)


def get_for_update(session: Session, escrow_id: uuid.UUID) -> Escrow:
    """``SELECT … FOR UPDATE`` (first lock in the fixed lock order)."""
    return lock_row(session, Escrow, escrow_id)


def get_by_reference(session: Session, reference: str) -> Escrow | None:
    return session.execute(select(Escrow).where(Escrow.reference == reference)).scalar_one_or_none()


def terms_of(session: Session, escrow_id: uuid.UUID) -> EscrowTerms | None:
    return session.get(EscrowTerms, escrow_id)


def new_reference(session: Session) -> str:
    """``ESC-YYYYMMDD-XXXXXX``, retried on the (unlikely) collision."""
    day = clock.now().strftime("%Y%m%d")
    for _ in range(10):
        ref = f"ESC-{day}-" + "".join(secrets.choice(_REF_ALPHABET) for _ in range(6))
        if get_by_reference(session, ref) is None:
            return ref
    raise RuntimeError("could not allocate a unique escrow reference")


def add(session: Session, obj):
    session.add(obj)
    session.flush()
    return obj


def encode_cursor(escrow: Escrow) -> str:
    raw = f"{escrow.created_at.isoformat()}|{escrow.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        created, eid = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return datetime.fromisoformat(created), uuid.UUID(eid)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValidationFailed("Invalid cursor", code="INVALID_CURSOR") from exc


def list_page(
    session: Session,
    *,
    party_user_id: uuid.UUID | None = None,
    role: str | None = None,
    merchant_client_id: uuid.UUID | None = None,
    state: str | None = None,
    cursor: str | None = None,
    limit: int = 20,
) -> tuple[list[Escrow], str | None]:
    """Newest first, keyset-paginated on (created_at, id)."""
    stmt = select(Escrow)
    if party_user_id is not None:
        if role == "BUYER":
            stmt = stmt.where(Escrow.buyer_id == party_user_id)
        elif role == "SELLER":
            stmt = stmt.where(Escrow.seller_id == party_user_id)
        else:
            stmt = stmt.where(or_(Escrow.buyer_id == party_user_id,
                                  Escrow.seller_id == party_user_id))
    if merchant_client_id is not None:
        stmt = stmt.where(Escrow.merchant_client_id == merchant_client_id)
    if state:
        stmt = stmt.where(Escrow.state == state)
    if cursor:
        created, eid = _decode_cursor(cursor)
        stmt = stmt.where(or_(Escrow.created_at < created,
                              and_(Escrow.created_at == created, Escrow.id < eid)))
    stmt = stmt.order_by(Escrow.created_at.desc(), Escrow.id.desc()).limit(limit + 1)
    rows = list(session.execute(stmt).scalars())
    has_more = len(rows) > limit
    rows = rows[:limit]
    return rows, (encode_cursor(rows[-1]) if has_more and rows else None)


def state_totals(session: Session, *, created_from: datetime, created_to: datetime,
                 transaction_type: str | None) -> dict[str, tuple[int, int]]:
    """ONE aggregate query: {state: (count, sum amount_vnd)} for escrows created in
    [created_from, created_to) (spec FR-071), optionally one transaction type."""
    stmt = (select(Escrow.state, func.count(), func.coalesce(func.sum(Escrow.amount_vnd), 0))
            .where(Escrow.created_at >= created_from, Escrow.created_at < created_to)
            .group_by(Escrow.state))
    if transaction_type:
        stmt = stmt.where(Escrow.transaction_type == transaction_type)
    return {state: (int(count), int(total)) for state, count, total in session.execute(stmt)}
