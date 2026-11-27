"""Foundation: audit_logs (append-only), idempotency_records, notifications.

Revision ID: 0001_foundation
Revises:
Create Date: 2026-11-23

Foreign keys from ``audit_logs.escrow_id`` and ``notifications.recipient_id/escrow_id``
are added by the users (T024) and escrow (T046) migrations once those tables exist.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_foundation"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------ audit_logs
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_type", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Text(), nullable=True),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("escrow_id", sa.Uuid(), nullable=True),
        sa.Column("entity_type", sa.Text(), nullable=True),
        sa.Column("entity_id", sa.Text(), nullable=True),
        sa.Column("previous_state", sa.Text(), nullable=True),
        sa.Column("new_state", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("correlation_id", sa.Text(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint(
            "actor_type IN ('GUEST', 'USER', 'ADMIN', 'MERCHANT', 'PROVIDER', 'SYSTEM')",
            name=op.f("ck_audit_logs_actor_type"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index("ix_audit_logs_escrow_id_occurred_at", "audit_logs",
                    ["escrow_id", "occurred_at"])
    op.create_index("ix_audit_logs_event_type_occurred_at", "audit_logs",
                    ["event_type", "occurred_at"])
    op.create_index("ix_audit_logs_occurred_at", "audit_logs", ["occurred_at"])
    op.execute(
        """
        CREATE FUNCTION audit_logs_block_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only (% blocked)', TG_OP
                USING ERRCODE = 'restrict_violation';
        END;
        $$;
        """
    )
    op.execute(
        "CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs "
        "FOR EACH ROW EXECUTE FUNCTION audit_logs_block_mutation();"
    )
    op.execute(
        "CREATE TRIGGER audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs "
        "FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_block_mutation();"
    )

    # ------------------------------------------------------------------ idempotency_records
    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_type", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column("response_body", postgresql.JSONB(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("actor_type IN ('USER', 'MERCHANT')",
                           name=op.f("ck_idempotency_records_actor_type")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_idempotency_records")),
        sa.UniqueConstraint("actor_type", "actor_id", "scope", "key",
                            name="uq_idempotency_records_actor_scope_key"),
    )

    # ------------------------------------------------------------------ notifications
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recipient_id", sa.Uuid(), nullable=False),
        sa.Column("escrow_id", sa.Uuid(), nullable=True),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "type IN ('ESCROW_CREATED', 'DELIVERY_RECORDED', 'REFUND_PROPOSED', "
            "'REFUND_RESPONDED', 'DISPUTE_OPENED', 'DISPUTE_RESOLVED', 'ESCROW_STATE_CHANGED')",
            name=op.f("ck_notifications_type"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
    )
    op.create_index("ix_notifications_recipient_read_created", "notifications",
                    ["recipient_id", "read_at", "created_at"])
    # Only read_at may change, and only from NULL to a value.
    op.execute(
        """
        CREATE FUNCTION notifications_only_mark_read() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'notifications cannot be deleted'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            IF NEW.id IS DISTINCT FROM OLD.id
               OR NEW.recipient_id IS DISTINCT FROM OLD.recipient_id
               OR NEW.escrow_id IS DISTINCT FROM OLD.escrow_id
               OR NEW.type IS DISTINCT FROM OLD.type
               OR NEW.message IS DISTINCT FROM OLD.message
               OR NEW.created_at IS DISTINCT FROM OLD.created_at
               OR (OLD.read_at IS NOT NULL AND NEW.read_at IS DISTINCT FROM OLD.read_at) THEN
                RAISE EXCEPTION 'only read_at may be set on notifications'
                    USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        "CREATE TRIGGER notifications_immutable BEFORE UPDATE OR DELETE ON notifications "
        "FOR EACH ROW EXECUTE FUNCTION notifications_only_mark_read();"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS notifications_immutable ON notifications;")
    op.execute("DROP FUNCTION IF EXISTS notifications_only_mark_read();")
    op.drop_index("ix_notifications_recipient_read_created", table_name="notifications")
    op.drop_table("notifications")
    op.drop_table("idempotency_records")
    op.execute("DROP TRIGGER IF EXISTS audit_logs_no_truncate ON audit_logs;")
    op.execute("DROP TRIGGER IF EXISTS audit_logs_append_only ON audit_logs;")
    op.execute("DROP FUNCTION IF EXISTS audit_logs_block_mutation();")
    op.drop_index("ix_audit_logs_occurred_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_event_type_occurred_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_escrow_id_occurred_at", table_name="audit_logs")
    op.drop_table("audit_logs")
