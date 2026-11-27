"""Users, admin permissions, payout destinations (T024).

Revision ID: 0002_users
Revises: 0001_foundation
Create Date: 2026-11-23

Also adds the deferred FK notifications.recipient_id -> users.id (see T018).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_users"
down_revision: str | None = "0001_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("login_identifier", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("failed_login_count", sa.Integer(), server_default=sa.text("0"),
                  nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('USER', 'ADMIN')", name=op.f("ck_users_role")),
        sa.CheckConstraint("status IN ('PENDING_MFA_ENROLLMENT', 'ACTIVE', 'DISABLED')",
                           name=op.f("ck_users_status")),
        sa.CheckConstraint("failed_login_count >= 0",
                           name=op.f("ck_users_failed_login_count_nonneg")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
    )
    op.create_index("uq_users_login_identifier_lower", "users",
                    [sa.text("lower(login_identifier)")], unique=True)
    op.create_index("ix_users_status", "users", ["status"])

    op.create_table(
        "admin_permissions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("permission", sa.Text(), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "permission IN ('DISPUTE_RESOLVE', 'POLICY_MANAGE', 'ANALYTICS_VIEW', "
            "'AUDIT_VIEW', 'RECONCILE')",
            name=op.f("ck_admin_permissions_permission"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_admin_permissions_user_id_users")),
        sa.PrimaryKeyConstraint("user_id", "permission", name=op.f("pk_admin_permissions")),
    )

    op.create_table(
        "payout_destinations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("account_ref", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("account_ref ~ '^SIM-BANK-[0-9]{12}$'",
                           name=op.f("ck_payout_destinations_account_ref_format")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_payout_destinations_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payout_destinations")),
        sa.UniqueConstraint("user_id", name=op.f("uq_payout_destinations_user_id")),
        sa.UniqueConstraint("account_ref", name=op.f("uq_payout_destinations_account_ref")),
    )
    # FR-007: the destination is never updated or deleted.
    op.execute(
        """
        CREATE FUNCTION payout_destinations_immutable() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'payout_destinations are immutable (% blocked)', TG_OP
                USING ERRCODE = 'restrict_violation';
        END;
        $$;
        """
    )
    op.execute(
        "CREATE TRIGGER payout_destinations_immutable BEFORE UPDATE OR DELETE "
        "ON payout_destinations FOR EACH ROW EXECUTE FUNCTION payout_destinations_immutable();"
    )

    op.create_foreign_key(
        op.f("fk_notifications_recipient_id_users"), "notifications", "users",
        ["recipient_id"], ["id"], ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_notifications_recipient_id_users"), "notifications",
                       type_="foreignkey")
    op.execute("DROP TRIGGER IF EXISTS payout_destinations_immutable ON payout_destinations;")
    op.execute("DROP FUNCTION IF EXISTS payout_destinations_immutable();")
    op.drop_table("payout_destinations")
    op.drop_table("admin_permissions")
    op.drop_index("ix_users_status", table_name="users")
    op.drop_index("uq_users_login_identifier_lower", table_name="users")
    op.drop_table("users")
