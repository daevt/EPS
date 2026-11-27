"""Escrow aggregate tables (data-model.md §4).

``Escrow.state`` is written ONLY by ``app.modules.escrow.state_machine`` (constitution II;
enforced by tests/unit/test_architecture.py).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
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
from sqlalchemy.orm import Mapped, mapped_column

from app.core import clock
from app.models_base import Base

STATES = (
    "AWAITING_SELLER",
    "AWAITING_FUNDING",
    "FUNDING_PENDING",
    "HELD",
    "DELIVERED",
    "RELEASE_PENDING",
    "REFUND_PENDING",
    "RELEASED",
    "REFUNDED",
    "CANCELLED",
)
TERMINAL_STATES = ("RELEASED", "REFUNDED", "CANCELLED")
FUNDED_STATES = ("HELD", "DELIVERED", "RELEASE_PENDING", "REFUND_PENDING", "RELEASED", "REFUNDED")
TRANSACTION_TYPES = ("GOODS", "SERVICES")
PROVIDERS = ("BANK", "GATEWAY")


class Escrow(Base):
    __tablename__ = "escrows"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    buyer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    seller_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_via: Mapped[str] = mapped_column(Text, nullable=False)
    merchant_client_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("merchant_clients.id", ondelete="RESTRICT")
    )
    transaction_type: Mapped[str] = mapped_column(Text, nullable=False)
    amount_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="VND", server_default=text("'VND'")
    )
    state: Mapped[str] = mapped_column(Text, nullable=False)
    seller_destination_ref: Mapped[str] = mapped_column(Text, nullable=False)
    funding_provider: Mapped[str | None] = mapped_column(Text)
    funding_source_ref: Mapped[str | None] = mapped_column(Text)
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    cancelled_by: Mapped[str | None] = mapped_column(Text)
    held_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=clock.now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=clock.now, onupdate=clock.now
    )

    __table_args__ = (
        CheckConstraint("amount_vnd > 0", name="amount_positive"),
        CheckConstraint("currency = 'VND'", name="currency_vnd"),
        CheckConstraint(f"state IN {STATES!r}", name="state"),
        CheckConstraint(f"transaction_type IN {TRANSACTION_TYPES!r}", name="transaction_type"),
        CheckConstraint("created_via IN ('USER', 'MERCHANT')", name="created_via"),
        CheckConstraint("funding_provider IS NULL OR funding_provider IN ('BANK', 'GATEWAY')",
                        name="funding_provider"),
        CheckConstraint("cancelled_by IS NULL OR cancelled_by IN ('BUYER', 'SELLER')",
                        name="cancelled_by"),
        CheckConstraint("buyer_id <> seller_id", name="buyer_not_seller"),
        CheckConstraint("(created_via = 'MERCHANT') = (merchant_client_id IS NOT NULL)",
                        name="merchant_owner"),
        CheckConstraint(
            f"state NOT IN {FUNDED_STATES!r} "
            "OR (funding_provider IS NOT NULL AND funding_source_ref IS NOT NULL)",
            name="funded_has_source",
        ),
        CheckConstraint("state <> 'CANCELLED' OR cancel_reason IS NOT NULL",
                        name="cancelled_has_reason"),
        Index("ix_escrows_buyer_created", "buyer_id", text("created_at DESC")),
        Index("ix_escrows_seller_created", "seller_id", text("created_at DESC")),
        Index("ix_escrows_merchant_created", "merchant_client_id", text("created_at DESC")),
        Index("ix_escrows_state", "state"),
        Index("ix_escrows_type_created", "transaction_type", "created_at"),
    )


class EscrowTerms(Base):
    """Terms are never editable; only ``locked_at`` may be set once (S1-AC6, trigger)."""

    __tablename__ = "escrow_terms"

    escrow_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("escrows.id", ondelete="RESTRICT"), primary_key=True
    )
    deliverable_description: Mapped[str] = mapped_column(Text, nullable=False)
    acceptance_criteria: Mapped[str] = mapped_column(Text, nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=clock.now
    )
