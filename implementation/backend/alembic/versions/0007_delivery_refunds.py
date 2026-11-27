"""Evidence files, deliveries, refund proposals (T088, T092, T095).

Revision ID: 0007_delivery_refunds
Revises: 0006_payments
Create Date: 2026-11-23
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_delivery_refunds"
down_revision: str | None = "0006_payments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _block_all(table: str, message: str) -> None:
    op.execute(f"""
        CREATE FUNCTION {table}_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '{message} (% blocked)', TG_OP USING ERRCODE = 'restrict_violation';
        END; $$;""")
    op.execute(f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} "
               f"FOR EACH ROW EXECUTE FUNCTION {table}_immutable();")


def upgrade() -> None:
    # ------------------------------------------------------------------ deliveries
    op.create_table(
        "deliveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("escrow_id", sa.Uuid(), nullable=False),
        sa.Column("seller_id", sa.Uuid(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["escrow_id"], ["escrows.id"], ondelete="RESTRICT",
                                name=op.f("fk_deliveries_escrow_id_escrows")),
        sa.ForeignKeyConstraint(["seller_id"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_deliveries_seller_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deliveries")),
        sa.UniqueConstraint("escrow_id", name=op.f("uq_deliveries_escrow_id")),
    )
    _block_all("deliveries", "delivery records are immutable")

    # ------------------------------------------------------------------ evidence_files
    op.create_table(
        "evidence_files",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("escrow_id", sa.Uuid(), nullable=False),
        sa.Column("delivery_id", sa.Uuid(), nullable=True),
        sa.Column("dispute_evidence_id", sa.Uuid(), nullable=True),
        sa.Column("original_filename", sa.Text(), nullable=False),
        sa.Column("media_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760",
                           name=op.f("ck_evidence_files_size")),
        sa.CheckConstraint("num_nonnulls(delivery_id, dispute_evidence_id) = 1",
                           name=op.f("ck_evidence_files_one_owner")),
        sa.CheckConstraint("media_type IN ('application/pdf', 'image/png', 'image/jpeg', "
                           "'text/plain')", name=op.f("ck_evidence_files_media_type")),
        sa.ForeignKeyConstraint(["escrow_id"], ["escrows.id"], ondelete="RESTRICT",
                                name=op.f("fk_evidence_files_escrow_id_escrows")),
        # H3: delivery FK is created here, together with the deliveries table.
        sa.ForeignKeyConstraint(["delivery_id"], ["deliveries.id"], ondelete="RESTRICT",
                                name=op.f("fk_evidence_files_delivery_id_deliveries")),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_evidence_files_uploaded_by_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence_files")),
    )
    op.create_index("ix_evidence_files_delivery_id", "evidence_files", ["delivery_id"])
    op.create_index("ix_evidence_files_dispute_evidence_id", "evidence_files",
                    ["dispute_evidence_id"])
    op.create_index("ix_evidence_files_escrow_id", "evidence_files", ["escrow_id"])
    _block_all("evidence_files", "evidence files are immutable")

    # ------------------------------------------------------------------ refund_proposals
    op.create_table(
        "refund_proposals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("escrow_id", sa.Uuid(), nullable=False),
        sa.Column("proposer_id", sa.Uuid(), nullable=False),
        sa.Column("proposer_role", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("responder_id", sa.Uuid(), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_by_dispute_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("proposer_role IN ('BUYER', 'SELLER')",
                           name=op.f("ck_refund_proposals_proposer_role")),
        sa.CheckConstraint(
            "status IN ('PENDING', 'WITHDRAWN', 'REJECTED', 'APPROVED', 'INVALIDATED')",
            name=op.f("ck_refund_proposals_status")),
        sa.CheckConstraint("responder_id IS NULL OR responder_id <> proposer_id",
                           name=op.f("ck_refund_proposals_no_self_response")),
        sa.ForeignKeyConstraint(["escrow_id"], ["escrows.id"], ondelete="RESTRICT",
                                name=op.f("fk_refund_proposals_escrow_id_escrows")),
        sa.ForeignKeyConstraint(["proposer_id"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_refund_proposals_proposer_id_users")),
        sa.ForeignKeyConstraint(["responder_id"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_refund_proposals_responder_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refund_proposals")),
    )
    op.create_index("uq_refund_proposals_pending_per_escrow", "refund_proposals", ["escrow_id"],
                    unique=True, postgresql_where=sa.text("status = 'PENDING'"))
    op.create_index("uq_refund_proposals_approved_per_escrow", "refund_proposals",
                    ["escrow_id"], unique=True, postgresql_where=sa.text("status = 'APPROVED'"))
    op.create_index("ix_refund_proposals_escrow_created", "refund_proposals",
                    ["escrow_id", "created_at"])
    # Final proposals never change again.
    op.execute("""
        CREATE FUNCTION refund_proposals_final_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'refund proposals cannot be deleted'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            IF OLD.status <> 'PENDING' THEN
                RAISE EXCEPTION 'final refund proposal is immutable'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
        END; $$;""")
    op.execute("CREATE TRIGGER refund_proposals_final_immutable BEFORE UPDATE OR DELETE "
               "ON refund_proposals FOR EACH ROW "
               "EXECUTE FUNCTION refund_proposals_final_immutable();")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS refund_proposals_final_immutable ON refund_proposals;")
    op.execute("DROP FUNCTION IF EXISTS refund_proposals_final_immutable();")
    for name in ("ix_refund_proposals_escrow_created", "uq_refund_proposals_approved_per_escrow",
                 "uq_refund_proposals_pending_per_escrow"):
        op.drop_index(name, table_name="refund_proposals")
    op.drop_table("refund_proposals")
    for table in ("evidence_files", "deliveries"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table};")
        op.execute(f"DROP FUNCTION IF EXISTS {table}_immutable();")
    for name in ("ix_evidence_files_escrow_id", "ix_evidence_files_dispute_evidence_id",
                 "ix_evidence_files_delivery_id"):
        op.drop_index(name, table_name="evidence_files")
    op.drop_table("evidence_files")
    op.drop_table("deliveries")
