"""Merchant clients (T037).

Revision ID: 0004_merchant
Revises: 0003_auth
Create Date: 2026-11-23
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_merchant"
down_revision: str | None = "0003_auth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "merchant_clients",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("secret_hash", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("bound_seller_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('ACTIVE', 'DISABLED')",
                           name=op.f("ck_merchant_clients_status")),
        sa.ForeignKeyConstraint(["bound_seller_id"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_merchant_clients_bound_seller_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_merchant_clients")),
        sa.UniqueConstraint("client_id", name=op.f("uq_merchant_clients_client_id")),
    )


def downgrade() -> None:
    op.drop_table("merchant_clients")
