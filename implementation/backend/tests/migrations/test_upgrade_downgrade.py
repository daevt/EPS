"""T022 — migrations are complete and reversible on an empty database.

The expected objects list grows as later migrations land.
"""

from alembic import command
from sqlalchemy import inspect, text

from tests.conftest import alembic_config, reset_schema

EXPECTED_TABLES = {
    "audit_logs", "idempotency_records", "notifications",
    "users", "admin_permissions", "payout_destinations",
    "mfa_methods", "login_challenges", "sessions", "merchant_clients",
    "policy_versions", "policy_snapshots", "escrows", "escrow_terms",
    "payment_attempts", "provider_messages", "reconciliation_flags",
    "deliveries", "evidence_files", "refund_proposals",
}
EXPECTED_TRIGGERS = {
    ("audit_logs", "audit_logs_append_only"),
    ("audit_logs", "audit_logs_no_truncate"),
    ("notifications", "notifications_immutable"),
    ("payout_destinations", "payout_destinations_immutable"),
    ("policy_versions", "policy_versions_immutable"),
    ("policy_snapshots", "policy_snapshots_immutable"),
    ("escrow_terms", "escrow_terms_guard"),
    ("payment_attempts", "payment_attempts_final_immutable"),
    ("deliveries", "deliveries_immutable"),
    ("evidence_files", "evidence_files_immutable"),
    ("refund_proposals", "refund_proposals_final_immutable"),
}
EXPECTED_CONSTRAINTS = {
    "ck_audit_logs_actor_type",
    "ck_idempotency_records_actor_type",
    "uq_idempotency_records_actor_scope_key",
    "ck_notifications_type",
    "fk_notifications_recipient_id_users",
    "ck_users_role",
    "ck_users_status",
    "ck_admin_permissions_permission",
    "ck_payout_destinations_account_ref_format",
    "uq_payout_destinations_user_id",
    "uq_mfa_methods_user_id",
    "uq_sessions_token_hash",
    "uq_merchant_clients_client_id",
    "fk_merchant_clients_bound_seller_id_users",
    "ck_escrows_amount_positive",
    "ck_escrows_currency_vnd",
    "ck_escrows_state",
    "ck_escrows_buyer_not_seller",
    "ck_escrows_merchant_owner",
    "ck_escrows_funded_has_source",
    "ck_escrows_cancelled_has_reason",
    "uq_escrows_reference",
    "uq_policy_versions_version",
    "uq_policy_snapshots_escrow_id",
    "fk_audit_logs_escrow_id_escrows",
    "fk_notifications_escrow_id_escrows",
    "ck_payment_attempts_release_via_bank",
    "ck_payment_attempts_retry_reason",
    "ck_payment_attempts_final_ts",
    "uq_payment_attempts_reference",
    "ck_evidence_files_one_owner",
    "ck_evidence_files_size",
    "fk_evidence_files_delivery_id_deliveries",
    "uq_deliveries_escrow_id",
    "ck_refund_proposals_no_self_response",
}
EXPECTED_INDEXES = {
    "uq_attempt_active_per_escrow",
    "uq_funding_success_per_escrow",
    "uq_payout_success_per_escrow",
    "uq_provider_ref",
    "uq_provider_messages_provider_message_id",
    "uq_reconciliation_flags_unauth_window",
    "uq_refund_proposals_pending_per_escrow",
    "uq_refund_proposals_approved_per_escrow",
}


def _triggers(conn) -> set[tuple[str, str]]:
    rows = conn.execute(text(
        "SELECT c.relname, t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
        "WHERE NOT t.tgisinternal"
    ))
    return {(r[0], r[1]) for r in rows}


def _constraints(conn) -> set[str]:
    rows = conn.execute(text(
        "SELECT conname FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace "
        "WHERE n.nspname = 'public'"
    ))
    return {r[0] for r in rows}


def test_upgrade_downgrade_upgrade(engine):
    reset_schema(engine)
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        assert EXPECTED_TABLES <= tables
        assert EXPECTED_TRIGGERS <= _triggers(conn)
        assert EXPECTED_CONSTRAINTS <= _constraints(conn)
        indexes = {r[0] for r in conn.execute(text(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"))}
        assert EXPECTED_INDEXES <= indexes

    command.downgrade(alembic_config(), "base")
    with engine.connect() as conn:
        assert set(inspect(conn).get_table_names()) <= {"alembic_version"}

    command.upgrade(alembic_config(), "head")
    with engine.connect() as conn:
        assert EXPECTED_TABLES <= set(inspect(conn).get_table_names())
        assert EXPECTED_TRIGGERS <= _triggers(conn)
        seed = conn.execute(text(
            "SELECT version, goods_evidence_required, services_evidence_required "
            "FROM policy_versions")).all()
        assert seed == [(1, False, True)]  # A2-AC5 defaults
