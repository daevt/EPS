"""Payment attempts, provider messages, reconciliation flags (data-model.md §5).

Integrity backstops (partial unique indexes, CHECKs, final-attempt immutability trigger)
are created in migration 0006 and mirrored here so autogenerate sees no drift.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core import clock
from app.models_base import Base

KINDS = ("FUNDING", "RELEASE", "REFUND")
PROVIDERS = ("BANK", "GATEWAY")
ATTEMPT_STATUSES = ("PENDING", "UNKNOWN", "SUCCEEDED", "FAILED")
NON_FINAL = ("PENDING", "UNKNOWN")
FINAL = ("SUCCEEDED", "FAILED")
TRIGGERS = ("B3", "B4", "U8", "A1", "A5_RETRY")
MESSAGE_OUTCOMES = ("APPLIED", "DUPLICATE", "NON_FINAL", "STALE_IGNORED", "MISMATCH",
                    "CONTRADICTION", "UNAUTHENTICATED", "UNKNOWN_ATTEMPT")
FLAG_REASONS = ("MISMATCH", "CONTRADICTION", "UNAUTHENTICATED", "UNKNOWN_ATTEMPT")


class PaymentAttempt(Base):
    __tablename__ = "payment_attempts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    escrow_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("escrows.id", ondelete="RESTRICT"), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    amount_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="VND",
                                          server_default=text("'VND'"))
    counterparty_ref: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    provider_ref: Mapped[str | None] = mapped_column(Text)
    confirmed_source_ref: Mapped[str | None] = mapped_column(Text)
    retry_of_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("payment_attempts.id", ondelete="RESTRICT"))
    initiated_by_type: Mapped[str] = mapped_column(Text, nullable=False)
    initiated_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    initiation_trigger: Mapped[str] = mapped_column(Text, nullable=False)
    initiation_reason: Mapped[str | None] = mapped_column(Text)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_result_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=clock.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=clock.now, onupdate=clock.now)

    __table_args__ = (
        CheckConstraint(f"kind IN {KINDS!r}", name="kind"),
        CheckConstraint(f"provider IN {PROVIDERS!r}", name="provider"),
        CheckConstraint(f"status IN {ATTEMPT_STATUSES!r}", name="status"),
        CheckConstraint(f"initiation_trigger IN {TRIGGERS!r}", name="trigger"),
        CheckConstraint("initiated_by_type IN ('USER', 'ADMIN', 'SYSTEM')",
                        name="initiated_by_type"),
        CheckConstraint("amount_vnd > 0", name="amount_positive"),
        CheckConstraint("currency = 'VND'", name="currency_vnd"),
        CheckConstraint("kind <> 'RELEASE' OR provider = 'BANK'", name="release_via_bank"),
        CheckConstraint("initiation_trigger <> 'A5_RETRY' OR "
                        "(retry_of_attempt_id IS NOT NULL AND initiation_reason IS NOT NULL)",
                        name="retry_reason"),
        CheckConstraint("(status IN ('SUCCEEDED', 'FAILED')) = (finalized_at IS NOT NULL)",
                        name="final_ts"),
        Index("uq_attempt_active_per_escrow", "escrow_id", unique=True,
              postgresql_where=text("status IN ('PENDING', 'UNKNOWN')")),
        Index("uq_funding_success_per_escrow", "escrow_id", unique=True,
              postgresql_where=text("kind = 'FUNDING' AND status = 'SUCCEEDED'")),
        Index("uq_payout_success_per_escrow", "escrow_id", unique=True,
              postgresql_where=text("kind IN ('RELEASE', 'REFUND') AND status = 'SUCCEEDED'")),
        Index("uq_provider_ref", "provider", "provider_ref", unique=True,
              postgresql_where=text("provider_ref IS NOT NULL")),
        Index("ix_payment_attempts_escrow_created", "escrow_id", "created_at"),
        Index("ix_payment_attempts_worklist", "status", "created_at",
              postgresql_where=text("status IN ('PENDING', 'UNKNOWN', 'FAILED')")),
    )


class ProviderMessage(Base):
    __tablename__ = "provider_messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    attempt_reference: Mapped[str | None] = mapped_column(Text)
    payment_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("payment_attempts.id", ondelete="RESTRICT"))
    reported_status: Mapped[str | None] = mapped_column(Text)
    reported_amount_vnd: Mapped[int | None] = mapped_column(BigInteger)
    reported_currency: Mapped[str | None] = mapped_column(Text)
    reported_counterparty_ref: Mapped[str | None] = mapped_column(Text)
    reported_source_ref: Mapped[str | None] = mapped_column(Text)
    signature_valid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                  default=clock.now)

    __table_args__ = (
        CheckConstraint(f"provider IN {PROVIDERS!r}", name="provider"),
        CheckConstraint("channel IN ('CALLBACK', 'STATUS_QUERY')", name="channel"),
        CheckConstraint(f"outcome IN {MESSAGE_OUTCOMES!r}", name="outcome"),
        Index("uq_provider_messages_provider_message_id", "provider", "provider_message_id",
              unique=True, postgresql_where=text("provider_message_id IS NOT NULL")),
        Index("ix_provider_messages_attempt_received", "payment_attempt_id", "received_at"),
    )


class ReconciliationFlag(Base):
    __tablename__ = "reconciliation_flags"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    payment_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("payment_attempts.id", ondelete="RESTRICT"))
    provider_message_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("provider_messages.id", ondelete="RESTRICT"), unique=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="OPEN")
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1,
                                                  server_default=text("1"))
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by_message_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("provider_messages.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=clock.now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                   default=clock.now)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(f"reason IN {FLAG_REASONS!r}", name="reason"),
        CheckConstraint("status IN ('OPEN', 'CLOSED')", name="status"),
        CheckConstraint("occurrence_count >= 1", name="occurrence_positive"),
        Index("uq_reconciliation_flags_unauth_window", "provider", "window_start", unique=True,
              postgresql_where=text("reason = 'UNAUTHENTICATED'")),
    )
