"""In-app notifications (data-model.md §7, spec AS-7).

``recipient_id`` references users (migration 0002); ``escrow_id`` references escrows
(migration 0005).
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models_base import Base

NOTIFICATION_TYPES = (
    "ESCROW_CREATED",
    "DELIVERY_RECORDED",
    "REFUND_PROPOSED",
    "REFUND_RESPONDED",
    "DISPUTE_OPENED",
    "DISPUTE_RESOLVED",
    "ESCROW_STATE_CHANGED",
)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    recipient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    escrow_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("escrows.id", ondelete="RESTRICT")
    )
    type: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(f"type IN {NOTIFICATION_TYPES!r}", name="type"),
        Index("ix_notifications_recipient_read_created",
              "recipient_id", "read_at", "created_at"),
    )
