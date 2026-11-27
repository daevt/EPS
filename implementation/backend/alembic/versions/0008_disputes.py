"""Disputes, dispute evidence, dispute decisions (T107).

Also adds the FKs deferred from 0007: ``evidence_files.dispute_evidence_id`` and
``refund_proposals.invalidated_by_dispute_id``.

Revision ID: 0008_disputes
Revises: 0007_delivery_refunds
Create Date: 2026-11-25
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_disputes"
down_revision: str | None = "0007_delivery_refunds"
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
    # ------------------------------------------------------------------ disputes
    op.create_table(
        "disputes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("escrow_id", sa.Uuid(), nullable=False),
        sa.Column("opened_by", sa.Uuid(), nullable=False),
        sa.Column("opener_role", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("evidence_revision", sa.Integer(), nullable=False,
                  server_default=sa.text("0")),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("opener_role IN ('BUYER', 'SELLER')",
                           name=op.f("ck_disputes_opener_role")),
        sa.CheckConstraint("status IN ('OPEN', 'RESOLVED')", name=op.f("ck_disputes_status")),
        sa.CheckConstraint("length(trim(reason)) > 0", name=op.f("ck_disputes_reason")),
        sa.CheckConstraint("evidence_revision >= 0", name=op.f("ck_disputes_revision")),
        sa.CheckConstraint("(status = 'RESOLVED') = (resolved_at IS NOT NULL)",
                           name=op.f("ck_disputes_resolved_at")),
        sa.ForeignKeyConstraint(["escrow_id"], ["escrows.id"], ondelete="RESTRICT",
                                name=op.f("fk_disputes_escrow_id_escrows")),
        sa.ForeignKeyConstraint(["opened_by"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_disputes_opened_by_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_disputes")),
        sa.UniqueConstraint("escrow_id", name=op.f("uq_disputes_escrow_id")),
    )
    op.create_index("ix_disputes_status_opened", "disputes", ["status", "opened_at"])
    # Identity columns never change; the revision only grows; a RESOLVED dispute is final.
    op.execute("""
        CREATE FUNCTION disputes_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'disputes cannot be deleted' USING ERRCODE = 'restrict_violation';
            END IF;
            IF OLD.status = 'RESOLVED' THEN
                RAISE EXCEPTION 'resolved dispute is immutable'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            IF NEW.escrow_id <> OLD.escrow_id OR NEW.opened_by <> OLD.opened_by
               OR NEW.opener_role <> OLD.opener_role OR NEW.reason <> OLD.reason
               OR NEW.opened_at <> OLD.opened_at THEN
                RAISE EXCEPTION 'dispute identity is immutable'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            IF NEW.evidence_revision < OLD.evidence_revision THEN
                RAISE EXCEPTION 'evidence revision cannot decrease'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
        END; $$;""")
    op.execute("CREATE TRIGGER disputes_guard BEFORE UPDATE OR DELETE ON disputes "
               "FOR EACH ROW EXECUTE FUNCTION disputes_guard();")

    # ------------------------------------------------------------------ dispute_evidence
    op.create_table(
        "dispute_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dispute_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("author_role", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("author_role IN ('BUYER', 'SELLER')",
                           name=op.f("ck_dispute_evidence_author_role")),
        sa.CheckConstraint("revision >= 1", name=op.f("ck_dispute_evidence_revision")),
        sa.CheckConstraint("length(trim(explanation)) > 0",
                           name=op.f("ck_dispute_evidence_explanation")),
        sa.ForeignKeyConstraint(["dispute_id"], ["disputes.id"], ondelete="RESTRICT",
                                name=op.f("fk_dispute_evidence_dispute_id_disputes")),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_dispute_evidence_author_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dispute_evidence")),
    )
    op.create_index("uq_dispute_evidence_dispute_revision", "dispute_evidence",
                    ["dispute_id", "revision"], unique=True)
    _block_all("dispute_evidence", "dispute evidence is immutable")
    # Backstop for U6-AC2: evidence can only be appended while the dispute is OPEN.
    op.execute("""
        CREATE FUNCTION dispute_evidence_requires_open() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (SELECT status FROM disputes WHERE id = NEW.dispute_id) <> 'OPEN' THEN
                RAISE EXCEPTION 'dispute evidence window is closed'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
        END; $$;""")
    op.execute("CREATE TRIGGER dispute_evidence_requires_open BEFORE INSERT "
               "ON dispute_evidence FOR EACH ROW "
               "EXECUTE FUNCTION dispute_evidence_requires_open();")

    # ------------------------------------------------------------------ dispute_decisions
    op.create_table(
        "dispute_decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dispute_id", sa.Uuid(), nullable=False),
        sa.Column("admin_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("reviewed_revision", sa.Integer(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("outcome IN ('RELEASE', 'REFUND')",
                           name=op.f("ck_dispute_decisions_outcome")),
        sa.CheckConstraint("length(trim(reason)) > 0", name=op.f("ck_dispute_decisions_reason")),
        sa.CheckConstraint("reviewed_revision >= 0",
                           name=op.f("ck_dispute_decisions_reviewed_revision")),
        sa.ForeignKeyConstraint(["dispute_id"], ["disputes.id"], ondelete="RESTRICT",
                                name=op.f("fk_dispute_decisions_dispute_id_disputes")),
        sa.ForeignKeyConstraint(["admin_id"], ["users.id"], ondelete="RESTRICT",
                                name=op.f("fk_dispute_decisions_admin_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dispute_decisions")),
        sa.UniqueConstraint("dispute_id", name=op.f("uq_dispute_decisions_dispute_id")),
    )
    _block_all("dispute_decisions", "dispute decisions are immutable")

    # ------------------------------------------------------------------ deferred FKs (0007)
    op.create_foreign_key(op.f("fk_evidence_files_dispute_evidence_id_dispute_evidence"),
                          "evidence_files", "dispute_evidence", ["dispute_evidence_id"],
                          ["id"], ondelete="RESTRICT")
    op.create_foreign_key(op.f("fk_refund_proposals_invalidated_by_dispute_id_disputes"),
                          "refund_proposals", "disputes", ["invalidated_by_dispute_id"],
                          ["id"], ondelete="RESTRICT")


def downgrade() -> None:
    op.drop_constraint(op.f("fk_refund_proposals_invalidated_by_dispute_id_disputes"),
                       "refund_proposals", type_="foreignkey")
    op.drop_constraint(op.f("fk_evidence_files_dispute_evidence_id_dispute_evidence"),
                       "evidence_files", type_="foreignkey")
    for table in ("dispute_decisions", "dispute_evidence"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table};")
        op.execute(f"DROP FUNCTION IF EXISTS {table}_immutable();")
    op.drop_table("dispute_decisions")
    op.execute("DROP TRIGGER IF EXISTS dispute_evidence_requires_open ON dispute_evidence;")
    op.execute("DROP FUNCTION IF EXISTS dispute_evidence_requires_open();")
    op.drop_index("uq_dispute_evidence_dispute_revision", table_name="dispute_evidence")
    op.drop_table("dispute_evidence")
    op.execute("DROP TRIGGER IF EXISTS disputes_guard ON disputes;")
    op.execute("DROP FUNCTION IF EXISTS disputes_guard();")
    op.drop_index("ix_disputes_status_opened", table_name="disputes")
    op.drop_table("disputes")
