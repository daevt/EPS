"""Identity tables (data-model.md §2): users, admin_permissions, payout_destinations."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core import clock
from app.models_base import Base

ROLES = ("USER", "ADMIN")
STATUSES = ("PENDING_MFA_ENROLLMENT", "ACTIVE", "DISABLED")
PERMISSIONS = ("DISPUTE_RESOLVE", "POLICY_MANAGE", "ANALYTICS_VIEW", "AUDIT_VIEW", "RECONCILE")


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    login_identifier: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False, default="USER")
    status: Mapped[str] = mapped_column(Text, nullable=False)
    failed_login_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=clock.now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=clock.now, onupdate=clock.now
    )

    __table_args__ = (
        CheckConstraint(f"role IN {ROLES!r}", name="role"),
        CheckConstraint(f"status IN {STATUSES!r}", name="status"),
        CheckConstraint("failed_login_count >= 0", name="failed_login_count_nonneg"),
        Index("uq_users_login_identifier_lower", func.lower(login_identifier), unique=True),
        Index("ix_users_status", "status"),
    )


class AdminPermission(Base):
    __tablename__ = "admin_permissions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
    )
    permission: Mapped[str] = mapped_column(Text, primary_key=True)
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=clock.now
    )

    __table_args__ = (CheckConstraint(f"permission IN {PERMISSIONS!r}", name="permission"),)


class PayoutDestination(Base):
    """Simulated bank account generated at activation (spec FR-007). Never updated."""

    __tablename__ = "payout_destinations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    account_ref: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=clock.now
    )

    __table_args__ = (
        CheckConstraint("account_ref ~ '^SIM-BANK-[0-9]{12}$'", name="account_ref_format"),
    )
