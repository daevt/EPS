"""Simulated provider ledger (database ``eps_mock``; tables created at startup)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


class MockBase(DeclarativeBase):
    metadata = MetaData()


class Instruction(MockBase):
    __tablename__ = "instructions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    eps_reference: Mapped[str] = mapped_column(Text, nullable=False)
    provider_ref: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    amount_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(Text, nullable=False)
    counterparty_ref: Mapped[str | None] = mapped_column(Text)
    callback_url: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="PENDING")
    source_ref: Mapped[str | None] = mapped_column(Text)
    held_callback: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    last_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    last_message_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                 onupdate=utcnow)

    __table_args__ = (
        UniqueConstraint("provider", "eps_reference", name="uq_instruction_provider_ref"),
        CheckConstraint("provider IN ('BANK', 'GATEWAY')", name="ck_instruction_provider"),
        CheckConstraint("status IN ('PENDING', 'SUCCEEDED', 'FAILED')",
                        name="ck_instruction_status"),
    )


class VoidedReference(MockBase):
    """Tombstone written when a status query answers NOT_FOUND (spec FR-032)."""

    __tablename__ = "voided_references"

    provider: Mapped[str] = mapped_column(Text, primary_key=True)
    eps_reference: Mapped[str] = mapped_column(Text, primary_key=True)
    voided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProviderSettings(MockBase):
    __tablename__ = "provider_settings"

    provider: Mapped[str] = mapped_column(Text, primary_key=True)
    dispatch_mode: Mapped[str] = mapped_column(Text, nullable=False, default="NORMAL")

    __table_args__ = (CheckConstraint("dispatch_mode IN ('NORMAL', 'TIMEOUT')",
                                      name="ck_dispatch_mode"),)


class SentCallback(MockBase):
    __tablename__ = "sent_callbacks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    instruction_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("instructions.id"))
    message_id: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status_code: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
