"""Payment attempts, provider messages, reconciliation flags (T067).

Revision ID: 0006_payments
Revises: 0005_escrow_policy
Create Date: 2026-11-23
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_payments"
down_revision: str | None = "0005_escrow_policy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payment_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("reference", sa.Text(), nullable=False),
        sa.Column("escrow_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("amount_vnd", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default=sa.text("'VND'"),
                  nullable=False),
        sa.Column("counterparty_ref", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("provider_ref", sa.Text(), nullable=True),
        sa.Column("confirmed_source_ref", sa.Text(), nullable=True),
        sa.Column("retry_of_attempt_id", sa.Uuid(), nullable=True),
        sa.Column("initiated_by_type", sa.Text(), nullable=False),
        sa.Column("initiated_by_id", sa.Uuid(), nullable=True),
        sa.Column("initiation_trigger", sa.Text(), nullable=False),
        sa.Column("initiation_reason", sa.Text(), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_result_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_code", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('FUNDING', 'RELEASE', 'REFUND')",
                           name=op.f("ck_payment_attempts_kind")),
        sa.CheckConstraint("provider IN ('BANK', 'GATEWAY')",
                           name=op.f("ck_payment_attempts_provider")),
        sa.CheckConstraint("status IN ('PENDING', 'UNKNOWN', 'SUCCEEDED', 'FAILED')",
                           name=op.f("ck_payment_attempts_status")),
        sa.CheckConstraint("initiation_trigger IN ('B3', 'B4', 'U8', 'A1', 'A5_RETRY')",
                           name=op.f("ck_payment_attempts_trigger")),
        sa.CheckConstraint("initiated_by_type IN ('USER', 'ADMIN', 'SYSTEM')",
                           name=op.f("ck_payment_attempts_initiated_by_type")),
        sa.CheckConstraint("amount_vnd > 0", name=op.f("ck_payment_attempts_amount_positive")),
        sa.CheckConstraint("currency = 'VND'", name=op.f("ck_payment_attempts_currency_vnd")),
        sa.CheckConstraint("kind <> 'RELEASE' OR provider = 'BANK'",
                           name=op.f("ck_payment_attempts_release_via_bank")),
        sa.CheckConstraint(
            "initiation_trigger <> 'A5_RETRY' OR "
            "(retry_of_attempt_id IS NOT NULL AND initiation_reason IS NOT NULL)",
            name=op.f("ck_payment_attempts_retry_reason")),
        sa.CheckConstraint("(status IN ('SUCCEEDED', 'FAILED')) = (finalized_at IS NOT NULL)",
                           name=op.f("ck_payment_attempts_final_ts")),
        sa.ForeignKeyConstraint(["escrow_id"], ["escrows.id"], ondelete="RESTRICT",
                                name=op.f("fk_payment_attempts_escrow_id_escrows")),
        sa.ForeignKeyConstraint(["retry_of_attempt_id"], ["payment_attempts.id"],
                                ondelete="RESTRICT",
                                name=op.f("fk_payment_attempts_retry_of_attempt_id_payment_attempts")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_attempts")),
        sa.UniqueConstraint("reference", name=op.f("uq_payment_attempts_reference")),
    )
    op.create_index("uq_attempt_active_per_escrow", "payment_attempts", ["escrow_id"],
                    unique=True, postgresql_where=sa.text("status IN ('PENDING', 'UNKNOWN')"))
    op.create_index("uq_funding_success_per_escrow", "payment_attempts", ["escrow_id"],
                    unique=True,
                    postgresql_where=sa.text("kind = 'FUNDING' AND status = 'SUCCEEDED'"))
    op.create_index("uq_payout_success_per_escrow", "payment_attempts", ["escrow_id"],
                    unique=True,
                    postgresql_where=sa.text(
                        "kind IN ('RELEASE', 'REFUND') AND status = 'SUCCEEDED'"))
    op.create_index("uq_provider_ref", "payment_attempts", ["provider", "provider_ref"],
                    unique=True, postgresql_where=sa.text("provider_ref IS NOT NULL"))
    op.create_index("ix_payment_attempts_escrow_created", "payment_attempts",
                    ["escrow_id", "created_at"])
    op.create_index("ix_payment_attempts_worklist", "payment_attempts", ["status", "created_at"],
                    postgresql_where=sa.text("status IN ('PENDING', 'UNKNOWN', 'FAILED')"))
    # Final attempts never change again (data-model.md §5).
    op.execute(
        """
        CREATE FUNCTION payment_attempts_final_immutable() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'payment attempts cannot be deleted'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            IF OLD.status IN ('SUCCEEDED', 'FAILED') THEN
                RAISE EXCEPTION 'final payment attempt % is immutable', OLD.reference
                    USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute("CREATE TRIGGER payment_attempts_final_immutable BEFORE UPDATE OR DELETE "
               "ON payment_attempts FOR EACH ROW "
               "EXECUTE FUNCTION payment_attempts_final_immutable();")

    op.create_table(
        "provider_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("provider_message_id", sa.Text(), nullable=True),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("attempt_reference", sa.Text(), nullable=True),
        sa.Column("payment_attempt_id", sa.Uuid(), nullable=True),
        sa.Column("reported_status", sa.Text(), nullable=True),
        sa.Column("reported_amount_vnd", sa.BigInteger(), nullable=True),
        sa.Column("reported_currency", sa.Text(), nullable=True),
        sa.Column("reported_counterparty_ref", sa.Text(), nullable=True),
        sa.Column("reported_source_ref", sa.Text(), nullable=True),
        sa.Column("signature_valid", sa.Boolean(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("raw_payload", postgresql.JSONB(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("provider IN ('BANK', 'GATEWAY')",
                           name=op.f("ck_provider_messages_provider")),
        sa.CheckConstraint("channel IN ('CALLBACK', 'STATUS_QUERY')",
                           name=op.f("ck_provider_messages_channel")),
        sa.CheckConstraint(
            "outcome IN ('APPLIED', 'DUPLICATE', 'NON_FINAL', 'STALE_IGNORED', 'MISMATCH', "
            "'CONTRADICTION', 'UNAUTHENTICATED', 'UNKNOWN_ATTEMPT')",
            name=op.f("ck_provider_messages_outcome")),
        sa.ForeignKeyConstraint(["payment_attempt_id"], ["payment_attempts.id"],
                                ondelete="RESTRICT",
                                name=op.f("fk_provider_messages_payment_attempt_id_payment_attempts")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_provider_messages")),
    )
    op.create_index("uq_provider_messages_provider_message_id", "provider_messages",
                    ["provider", "provider_message_id"], unique=True,
                    postgresql_where=sa.text("provider_message_id IS NOT NULL"))
    op.create_index("ix_provider_messages_attempt_received", "provider_messages",
                    ["payment_attempt_id", "received_at"])

    op.create_table(
        "reconciliation_flags",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("payment_attempt_id", sa.Uuid(), nullable=True),
        sa.Column("provider_message_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by_message_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "reason IN ('MISMATCH', 'CONTRADICTION', 'UNAUTHENTICATED', 'UNKNOWN_ATTEMPT')",
            name=op.f("ck_reconciliation_flags_reason")),
        sa.CheckConstraint("status IN ('OPEN', 'CLOSED')",
                           name=op.f("ck_reconciliation_flags_status")),
        sa.CheckConstraint("occurrence_count >= 1",
                           name=op.f("ck_reconciliation_flags_occurrence_positive")),
        sa.ForeignKeyConstraint(["payment_attempt_id"], ["payment_attempts.id"],
                                ondelete="RESTRICT",
                                name=op.f("fk_reconciliation_flags_payment_attempt_id_payment_attempts")),
        sa.ForeignKeyConstraint(["provider_message_id"], ["provider_messages.id"],
                                ondelete="RESTRICT",
                                name=op.f("fk_reconciliation_flags_provider_message_id_provider_messages")),
        sa.ForeignKeyConstraint(["closed_by_message_id"], ["provider_messages.id"],
                                ondelete="RESTRICT",
                                name=op.f("fk_reconciliation_flags_closed_by_message_id_provider_messages")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reconciliation_flags")),
        sa.UniqueConstraint("provider_message_id",
                            name=op.f("uq_reconciliation_flags_provider_message_id")),
    )
    op.create_index("uq_reconciliation_flags_unauth_window", "reconciliation_flags",
                    ["provider", "window_start"], unique=True,
                    postgresql_where=sa.text("reason = 'UNAUTHENTICATED'"))


def downgrade() -> None:
    op.drop_index("uq_reconciliation_flags_unauth_window", table_name="reconciliation_flags")
    op.drop_table("reconciliation_flags")
    op.drop_index("ix_provider_messages_attempt_received", table_name="provider_messages")
    op.drop_index("uq_provider_messages_provider_message_id", table_name="provider_messages")
    op.drop_table("provider_messages")
    op.execute("DROP TRIGGER IF EXISTS payment_attempts_final_immutable ON payment_attempts;")
    op.execute("DROP FUNCTION IF EXISTS payment_attempts_final_immutable();")
    for name in ("ix_payment_attempts_worklist", "ix_payment_attempts_escrow_created",
                 "uq_provider_ref", "uq_payout_success_per_escrow",
                 "uq_funding_success_per_escrow", "uq_attempt_active_per_escrow"):
        op.drop_index(name, table_name="payment_attempts")
    op.drop_table("payment_attempts")
