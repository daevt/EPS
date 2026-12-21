"""Evidence file metadata (data-model.md §4, spec FR-086–FR-088). Immutable once stored.

``escrow_id`` is an implementation addition (denormalized, immutable): it lets the download
access check resolve the owning escrow without reading delivery or dispute tables.
``dispute_evidence_id`` gets its FK in migration 0008_disputes.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core import clock
from app.models_base import Base

MAX_FILE_BYTES = 10 * 1024 * 1024


class EvidenceFile(Base):
    __tablename__ = "evidence_files"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    escrow_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("escrows.id", ondelete="RESTRICT"), nullable=False)
    delivery_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("deliveries.id", ondelete="RESTRICT"))
    dispute_evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("dispute_evidence.id", ondelete="RESTRICT"))
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=clock.now)

    __table_args__ = (
        CheckConstraint(f"size_bytes > 0 AND size_bytes <= {MAX_FILE_BYTES}", name="size"),
        CheckConstraint("num_nonnulls(delivery_id, dispute_evidence_id) = 1", name="one_owner"),
        CheckConstraint("media_type IN ('application/pdf', 'image/png', 'image/jpeg', "
                        "'text/plain')", name="media_type"),
        Index("ix_evidence_files_delivery_id", "delivery_id"),
        Index("ix_evidence_files_dispute_evidence_id", "dispute_evidence_id"),
        Index("ix_evidence_files_escrow_id", "escrow_id"),
    )
