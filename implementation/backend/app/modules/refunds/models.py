"""Full-refund proposals (data-model.md §6, spec U7/U8, FR-040–FR-043).

There is no amount column: a proposal is always for the escrow's full amount, so partial
refunds are impossible by construction. Final rows are immutable (trigger).
``invalidated_by_dispute_id`` gets its FK in migration 0008_disputes.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core import clock
from app.models_base import Base

STATUSES = ("PENDING", "WITHDRAWN", "REJECTED", "APPROVED", "INVALIDATED")


class RefundProposal(Base):
    __tablename__ = "refund_proposals"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    escrow_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("escrows.id", ondelete="RESTRICT"), nullable=False)
    proposer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    proposer_role: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="PENDING")
    responder_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"))
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidated_by_dispute_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("disputes.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=clock.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=clock.now, onupdate=clock.now)

    __table_args__ = (
        CheckConstraint("proposer_role IN ('BUYER', 'SELLER')", name="proposer_role"),
        CheckConstraint(f"status IN {STATUSES!r}", name="status"),
        CheckConstraint("responder_id IS NULL OR responder_id <> proposer_id",
                        name="no_self_response"),
        Index("uq_refund_proposals_pending_per_escrow", "escrow_id", unique=True,
              postgresql_where=text("status = 'PENDING'")),
        Index("uq_refund_proposals_approved_per_escrow", "escrow_id", unique=True,
              postgresql_where=text("status = 'APPROVED'")),
        Index("ix_refund_proposals_escrow_created", "escrow_id", "created_at"),
    )
