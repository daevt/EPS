"""Payments data access."""

import uuid
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.modules.payments.models import (
    NON_FINAL,
    PaymentAttempt,
    ProviderMessage,
    ReconciliationFlag,
)


def get(session: Session, attempt_id: uuid.UUID) -> PaymentAttempt | None:
    return session.get(PaymentAttempt, attempt_id)


def get_for_update(session: Session, attempt_id: uuid.UUID) -> PaymentAttempt | None:
    return session.execute(
        select(PaymentAttempt).where(PaymentAttempt.id == attempt_id).with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()


def by_reference(session: Session, reference: str) -> PaymentAttempt | None:
    return session.execute(
        select(PaymentAttempt).where(PaymentAttempt.reference == reference)
    ).scalar_one_or_none()


def reference_exists(session: Session, reference: str) -> bool:
    return by_reference(session, reference) is not None


def active_for_escrow(session: Session, escrow_id: uuid.UUID) -> PaymentAttempt | None:
    return session.execute(
        select(PaymentAttempt).where(PaymentAttempt.escrow_id == escrow_id,
                                     PaymentAttempt.status.in_(NON_FINAL))
    ).scalar_one_or_none()


def latest_for_escrow(session: Session, escrow_id: uuid.UUID) -> PaymentAttempt | None:
    return session.execute(
        select(PaymentAttempt).where(PaymentAttempt.escrow_id == escrow_id)
        .order_by(PaymentAttempt.created_at.desc(), PaymentAttempt.id.desc()).limit(1)
    ).scalar_one_or_none()


def for_escrow(session: Session, escrow_id: uuid.UUID) -> list[PaymentAttempt]:
    return list(session.execute(
        select(PaymentAttempt).where(PaymentAttempt.escrow_id == escrow_id)
        .order_by(PaymentAttempt.created_at, PaymentAttempt.id)
    ).scalars())


def stale_pending(session: Session, cutoff: datetime) -> list[tuple[uuid.UUID, uuid.UUID]]:
    rows = session.execute(
        select(PaymentAttempt.id, PaymentAttempt.escrow_id)
        .where(PaymentAttempt.status == "PENDING", PaymentAttempt.created_at < cutoff)
    ).all()
    return [(r[0], r[1]) for r in rows]


def message_exists(session: Session, provider: str, provider_message_id: str) -> bool:
    return session.execute(
        select(ProviderMessage.id).where(ProviderMessage.provider == provider,
                                         ProviderMessage.provider_message_id
                                         == provider_message_id)
    ).first() is not None


def open_flags_for_attempt(session: Session, attempt_id: uuid.UUID) -> list[ReconciliationFlag]:
    return list(session.execute(
        select(ReconciliationFlag).where(ReconciliationFlag.payment_attempt_id == attempt_id,
                                         ReconciliationFlag.status == "OPEN")
    ).scalars())


def has_retry(session: Session, attempt_id: uuid.UUID) -> bool:
    return session.execute(
        select(PaymentAttempt.id).where(PaymentAttempt.retry_of_attempt_id == attempt_id)
    ).first() is not None


def worklist(session: Session, statuses: list[str] | None) -> list[PaymentAttempt]:
    """A5 worklist. Default: unresolved attempts of any kind plus FAILED payouts."""
    stmt = select(PaymentAttempt).order_by(PaymentAttempt.created_at, PaymentAttempt.id)
    if statuses:
        stmt = stmt.where(PaymentAttempt.status.in_(statuses))
    else:
        stmt = stmt.where(or_(PaymentAttempt.status.in_(NON_FINAL),
                              (PaymentAttempt.status == "FAILED")
                              & PaymentAttempt.kind.in_(("RELEASE", "REFUND"))))
    return list(session.execute(stmt).scalars())


def flags(session: Session, status: str | None) -> list[tuple[ReconciliationFlag, str | None]]:
    stmt = (select(ReconciliationFlag, PaymentAttempt.reference)
            .outerjoin(PaymentAttempt,
                       PaymentAttempt.id == ReconciliationFlag.payment_attempt_id)
            .order_by(ReconciliationFlag.created_at, ReconciliationFlag.id))
    if status:
        stmt = stmt.where(ReconciliationFlag.status == status)
    return [(f, ref) for f, ref in session.execute(stmt).all()]


def add(session: Session, obj):
    session.add(obj)
    session.flush()
    return obj
