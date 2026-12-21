"""Policy versions (+ seed v1), escrows, escrow terms, policy snapshots (T045, T047).

Revision ID: 0005_escrow_policy
Revises: 0004_merchant
Create Date: 2026-11-23

Also adds the deferred FKs audit_logs.escrow_id and notifications.escrow_id -> escrows.id.
"""
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0005_escrow_policy"
down_revision: str | None = "0004_merchant"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATES = ("'AWAITING_SELLER', 'AWAITING_FUNDING', 'FUNDING_PENDING', 'HELD', 'DELIVERED', "
          "'RELEASE_PENDING', 'REFUND_PENDING', 'RELEASED', 'REFUNDED', 'CANCELLED'")
FUNDED = "'HELD', 'DELIVERED', 'RELEASE_PENDING', 'REFUND_PENDING', 'RELEASED', 'REFUNDED'"


def _immutable_trigger(table: str, message: str) -> None:
    op.execute(
        f"""
        CREATE FUNCTION {table}_immutable() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '{message} (% blocked)', TG_OP USING ERRCODE = 'restrict_violation';
        END;
        $$;
        """
    )
    op.execute(f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} "
               f"FOR EACH ROW EXECUTE FUNCTION {table}_immutable();")


def upgrade() -> None:
    # ------------------------------------------------------------------ policy_versions
    policy_versions = op.create_table(
        "policy_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("goods_evidence_required", sa.Boolean(), nullable=False),
        sa.Column("services_evidence_required", sa.Boolean(), nullable=False),
        sa.Column("change_reason", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_policy_versions_created_by_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policy_versions")),
        sa.UniqueConstraint("version", name=op.f("uq_policy_versions_version")),
    )
    _immutable_trigger("policy_versions", "policy versions are immutable")
    # A2-AC5: initial policy — GOODS evidence optional, SERVICES evidence required (SD S2).
    op.bulk_insert(policy_versions, [{
        "id": uuid.uuid4(), "version": 1, "goods_evidence_required": False,
        "services_evidence_required": True,
        "change_reason": "Initial policy (report SD S2 defaults)", "created_by": None,
        "created_at": datetime(2026, 11, 23, tzinfo=UTC),
    }])

    # ------------------------------------------------------------------ escrows
    op.create_table(
        "escrows",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("reference", sa.Text(), nullable=False),
        sa.Column("buyer_id", sa.Uuid(), nullable=False),
        sa.Column("seller_id", sa.Uuid(), nullable=False),
        sa.Column("created_via", sa.Text(), nullable=False),
        sa.Column("merchant_client_id", sa.Uuid(), nullable=True),
        sa.Column("transaction_type", sa.Text(), nullable=False),
        sa.Column("amount_vnd", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default=sa.text("'VND'"),
                  nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("seller_destination_ref", sa.Text(), nullable=False),
        sa.Column("funding_provider", sa.Text(), nullable=True),
        sa.Column("funding_source_ref", sa.Text(), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("cancelled_by", sa.Text(), nullable=True),
        sa.Column("held_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("state_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount_vnd > 0", name=op.f("ck_escrows_amount_positive")),
        sa.CheckConstraint("currency = 'VND'", name=op.f("ck_escrows_currency_vnd")),
        sa.CheckConstraint(f"state IN ({STATES})", name=op.f("ck_escrows_state")),
        sa.CheckConstraint("transaction_type IN ('GOODS', 'SERVICES')",
                           name=op.f("ck_escrows_transaction_type")),
        sa.CheckConstraint("created_via IN ('USER', 'MERCHANT')",
                           name=op.f("ck_escrows_created_via")),
        sa.CheckConstraint(
            "funding_provider IS NULL OR funding_provider IN ('BANK', 'GATEWAY')",
            name=op.f("ck_escrows_funding_provider")),
        sa.CheckConstraint("cancelled_by IS NULL OR cancelled_by IN ('BUYER', 'SELLER')",
                           name=op.f("ck_escrows_cancelled_by")),
        sa.CheckConstraint("buyer_id <> seller_id", name=op.f("ck_escrows_buyer_not_seller")),
        sa.CheckConstraint("(created_via = 'MERCHANT') = (merchant_client_id IS NOT NULL)",
                           name=op.f("ck_escrows_merchant_owner")),
        sa.CheckConstraint(
            f"state NOT IN ({FUNDED}) "
            "OR (funding_provider IS NOT NULL AND funding_source_ref IS NOT NULL)",
            name=op.f("ck_escrows_funded_has_source")),
        sa.CheckConstraint("state <> 'CANCELLED' OR cancel_reason IS NOT NULL",
                           name=op.f("ck_escrows_cancelled_has_reason")),
        sa.ForeignKeyConstraint(["buyer_id"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_escrows_buyer_id_users")),
        sa.ForeignKeyConstraint(["seller_id"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_escrows_seller_id_users")),
        sa.ForeignKeyConstraint(["merchant_client_id"], ["merchant_clients.id"],
                                ondelete="RESTRICT",
                                name=op.f("fk_escrows_merchant_client_id_merchant_clients")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_escrows")),
        sa.UniqueConstraint("reference", name=op.f("uq_escrows_reference")),
    )
    op.create_index("ix_escrows_buyer_created", "escrows", ["buyer_id", sa.text("created_at DESC")])
    op.create_index("ix_escrows_seller_created", "escrows",
                    ["seller_id", sa.text("created_at DESC")])
    op.create_index("ix_escrows_merchant_created", "escrows",
                    ["merchant_client_id", sa.text("created_at DESC")])
    op.create_index("ix_escrows_state", "escrows", ["state"])
    op.create_index("ix_escrows_type_created", "escrows", ["transaction_type", "created_at"])

    # ------------------------------------------------------------------ escrow_terms
    op.create_table(
        "escrow_terms",
        sa.Column("escrow_id", sa.Uuid(), nullable=False),
        sa.Column("deliverable_description", sa.Text(), nullable=False),
        sa.Column("acceptance_criteria", sa.Text(), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["escrow_id"], ["escrows.id"], ondelete="RESTRICT",
                                name=op.f("fk_escrow_terms_escrow_id_escrows")),
        sa.PrimaryKeyConstraint("escrow_id", name=op.f("pk_escrow_terms")),
    )
    # S1-AC6: terms text never changes; locked_at may only go NULL -> value once.
    op.execute(
        """
        CREATE FUNCTION escrow_terms_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'escrow terms cannot be deleted'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            IF NEW.escrow_id IS DISTINCT FROM OLD.escrow_id
               OR NEW.deliverable_description IS DISTINCT FROM OLD.deliverable_description
               OR NEW.acceptance_criteria IS DISTINCT FROM OLD.acceptance_criteria
               OR NEW.created_at IS DISTINCT FROM OLD.created_at
               OR (OLD.locked_at IS NOT NULL AND NEW.locked_at IS DISTINCT FROM OLD.locked_at)
            THEN
                RAISE EXCEPTION 'escrow terms are immutable (only locked_at may be set once)'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute("CREATE TRIGGER escrow_terms_guard BEFORE UPDATE OR DELETE ON escrow_terms "
               "FOR EACH ROW EXECUTE FUNCTION escrow_terms_guard();")

    # ------------------------------------------------------------------ policy_snapshots
    op.create_table(
        "policy_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("escrow_id", sa.Uuid(), nullable=False),
        sa.Column("policy_version_id", sa.Uuid(), nullable=False),
        sa.Column("goods_evidence_required", sa.Boolean(), nullable=False),
        sa.Column("services_evidence_required", sa.Boolean(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["escrow_id"], ["escrows.id"], ondelete="RESTRICT",
                                name=op.f("fk_policy_snapshots_escrow_id_escrows")),
        sa.ForeignKeyConstraint(["policy_version_id"], ["policy_versions.id"],
                                ondelete="RESTRICT",
                                name=op.f("fk_policy_snapshots_policy_version_id_policy_versions")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policy_snapshots")),
        sa.UniqueConstraint("escrow_id", name=op.f("uq_policy_snapshots_escrow_id")),
    )
    _immutable_trigger("policy_snapshots", "policy snapshots are immutable")

    # ------------------------------------------------------------------ deferred FKs
    op.create_foreign_key(op.f("fk_audit_logs_escrow_id_escrows"), "audit_logs", "escrows",
                          ["escrow_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key(op.f("fk_notifications_escrow_id_escrows"), "notifications",
                          "escrows", ["escrow_id"], ["id"], ondelete="RESTRICT")


def downgrade() -> None:
    op.drop_constraint(op.f("fk_notifications_escrow_id_escrows"), "notifications",
                       type_="foreignkey")
    op.drop_constraint(op.f("fk_audit_logs_escrow_id_escrows"), "audit_logs", type_="foreignkey")
    for table in ("policy_snapshots",):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table};")
        op.execute(f"DROP FUNCTION IF EXISTS {table}_immutable();")
    op.drop_table("policy_snapshots")
    op.execute("DROP TRIGGER IF EXISTS escrow_terms_guard ON escrow_terms;")
    op.execute("DROP FUNCTION IF EXISTS escrow_terms_guard();")
    op.drop_table("escrow_terms")
    for name in ("ix_escrows_type_created", "ix_escrows_state", "ix_escrows_merchant_created",
                 "ix_escrows_seller_created", "ix_escrows_buyer_created"):
        op.drop_index(name, table_name="escrows")
    op.drop_table("escrows")
    op.execute("DROP TRIGGER IF EXISTS policy_versions_immutable ON policy_versions;")
    op.execute("DROP FUNCTION IF EXISTS policy_versions_immutable();")
    op.drop_table("policy_versions")
