"""T016 — audit records are append-only at the database level (FR-081, AS-19)."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.modules.audit import service as audit
from app.modules.audit.models import AuditLog


def test_record_inserts_sanitized_event(db_session, frozen_clock):
    entry = audit.record(
        db_session,
        actor_type="SYSTEM",
        event_type="TEST_EVENT",
        reason="because",
        correlation_id="corr-1",
        details={"password": "hunter2", "nested": {"client_secret": "x"}, "amount_vnd": 1000},
    )
    stored = db_session.get(AuditLog, entry.id)
    assert stored.occurred_at == frozen_clock.current
    assert stored.correlation_id == "corr-1"
    assert stored.details == {
        "password": "[REDACTED]", "nested": {"client_secret": "[REDACTED]"}, "amount_vnd": 1000
    }


def test_unknown_actor_type_rejected(db_session):
    with pytest.raises(ValueError):
        audit.record(db_session, actor_type="ROBOT", event_type="X")


@pytest.mark.parametrize("statement", [
    "UPDATE audit_logs SET reason = 'changed'",
    "DELETE FROM audit_logs",
    "TRUNCATE audit_logs",
])
def test_mutation_is_blocked_by_trigger(db_session, statement):
    audit.record(db_session, actor_type="SYSTEM", event_type="TEST_EVENT")
    with pytest.raises(DBAPIError, match="append-only"), db_session.begin_nested():
        db_session.execute(text(statement))
