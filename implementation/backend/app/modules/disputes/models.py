"""Disputes, revisioned evidence and the single Admin decision (data-model.md §6; spec U5,
U6, A1, FR-050–FR-054, AS-17).

* ``disputes.escrow_id`` is UNIQUE: at most one dispute per escrow, ever.
* ``dispute_evidence`` is append-only; ``revision`` is unique per dispute (opening proof is
  revision 1, each U6 submission adds 1).
* ``dispute_decisions.dispute_id`` is UNIQUE: one final, reasoned decision.
Evidence and decisions are immutable (triggers); a RESOLVED dispute never changes again.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core import clock
from app.models_base import Base

STATUSES = ("OPEN", "RESOLVED")
OUTCOMES = ("RELEASE", "REFUND")


class Dispute(Base):
    __tablename__ = "disputes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    escrow_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("escrows.id", ondelete="RESTRICT"), nullable=False, unique=True)
    opened_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    opener_role: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="OPEN")
    evidence_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                                   server_default=text("0"))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                default=clock.now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("opener_role IN ('BUYER', 'SELLER')", name="opener_role"),
        CheckConstraint(f"status IN {STATUSES!r}", name="status"),
        CheckConstraint("length(trim(reason)) > 0", name="reason"),
        CheckConstraint("evidence_revision >= 0", name="revision"),
        CheckConstraint("(status = 'RESOLVED') = (resolved_at IS NOT NULL)",
                        name="resolved_at"),
        Index("ix_disputes_status_opened", "status", "opened_at"),
    )


class DisputeEvidence(Base):
    __tablename__ = "dispute_evidence"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dispute_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("disputes.id", ondelete="RESTRICT"), nullable=False)
    author_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    author_role: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=clock.now)

    __table_args__ = (
        CheckConstraint("author_role IN ('BUYER', 'SELLER')", name="author_role"),
        CheckConstraint("revision >= 1", name="revision"),
        CheckConstraint("length(trim(explanation)) > 0", name="explanation"),
        Index("uq_dispute_evidence_dispute_revision", "dispute_id", "revision", unique=True),
    )


class DisputeDecision(Base):
    __tablename__ = "dispute_decisions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dispute_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("disputes.id", ondelete="RESTRICT"), nullable=False, unique=True)
    admin_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    reviewed_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=clock.now)

    __table_args__ = (
        CheckConstraint(f"outcome IN {OUTCOMES!r}", name="outcome"),
        CheckConstraint("length(trim(reason)) > 0", name="reason"),
        CheckConstraint("reviewed_revision >= 0", name="reviewed_revision"),
    )
