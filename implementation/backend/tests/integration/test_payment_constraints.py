"""T084 — every payments constraint and trigger rejects a violating write."""

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core import clock, errors
from app.modules.payments import service as payments  # noqa: F401  (registers codes)
from app.modules.payments.models import PaymentAttempt, ProviderMessage, ReconciliationFlag
from tests.factories import force_state, make_escrow


@pytest.fixture
def escrow(db_session):
    e = make_escrow(db_session)
    force_state(db_session, e, "FUNDING_PENDING")
    return e


def _attempt(escrow, **overrides) -> PaymentAttempt:
    values = dict(id=uuid.uuid4(), reference=f"PAY-T-{uuid.uuid4().hex[:8]}", escrow_id=escrow.id,
                  kind="FUNDING", provider="BANK", amount_vnd=escrow.amount_vnd, currency="VND",
                  status="PENDING", initiated_by_type="USER", initiation_trigger="B3")
    values.update(overrides)
    return PaymentAttempt(**values)


def _violates(db_session, *objs):
    with pytest.raises(IntegrityError) as exc, db_session.begin_nested():
        for o in objs:
            db_session.add(o)
            db_session.flush()
    return exc.value.orig.diag.constraint_name


@pytest.mark.parametrize("overrides,constraint", [
    ({"kind": "RELEASE", "provider": "GATEWAY"}, "ck_payment_attempts_release_via_bank"),
    ({"amount_vnd": 0}, "ck_payment_attempts_amount_positive"),
    ({"currency": "USD"}, "ck_payment_attempts_currency_vnd"),
    ({"status": "LOST"}, "ck_payment_attempts_status"),
    ({"initiation_trigger": "A5_RETRY"}, "ck_payment_attempts_retry_reason"),
    ({"status": "SUCCEEDED"}, "ck_payment_attempts_final_ts"),
    ({"status": "PENDING", "finalized_at": clock.now()}, "ck_payment_attempts_final_ts"),
])
def test_check_constraints(db_session, escrow, overrides, constraint):
    assert _violates(db_session, _attempt(escrow, **overrides)) == constraint


def test_one_active_attempt_per_escrow(db_session, escrow):
    db_session.add(_attempt(escrow))
    db_session.flush()
    assert _violates(db_session, _attempt(escrow, status="UNKNOWN")) == \
        "uq_attempt_active_per_escrow"


def test_one_successful_funding_and_payout(db_session, escrow):
    now = clock.now()
    db_session.add(_attempt(escrow, status="SUCCEEDED", finalized_at=now))
    db_session.flush()
    assert _violates(db_session, _attempt(escrow, status="SUCCEEDED", finalized_at=now)) == \
        "uq_funding_success_per_escrow"
    db_session.add(_attempt(escrow, kind="RELEASE", status="SUCCEEDED", finalized_at=now,
                            initiation_trigger="B4"))
    db_session.flush()
    assert _violates(db_session, _attempt(escrow, kind="REFUND", status="SUCCEEDED",
                                          finalized_at=now, initiation_trigger="U8")) == \
        "uq_payout_success_per_escrow"


def test_provider_ref_unique(db_session, escrow):
    db_session.add(_attempt(escrow, provider_ref="BANK-1", status="FAILED",
                            finalized_at=clock.now()))
    db_session.flush()
    assert _violates(db_session, _attempt(escrow, provider_ref="BANK-1")) == "uq_provider_ref"


@pytest.mark.parametrize("statement", [
    "UPDATE payment_attempts SET status = 'SUCCEEDED' WHERE status = 'FAILED'",
    "UPDATE payment_attempts SET failure_code = 'x'",
    "DELETE FROM payment_attempts",
])
def test_final_attempts_are_immutable(db_session, escrow, statement):
    db_session.add(_attempt(escrow, status="FAILED", finalized_at=clock.now()))
    db_session.flush()
    with pytest.raises(DBAPIError, match="immutable|cannot be deleted"), \
            db_session.begin_nested():
        db_session.execute(text(statement))


def test_provider_message_id_unique_only_when_present(db_session):
    def msg(mid):
        return ProviderMessage(provider="BANK", provider_message_id=mid, channel="CALLBACK",
                               signature_valid=mid is not None,
                               outcome="UNAUTHENTICATED" if mid is None else "APPLIED",
                               raw_payload={})
    db_session.add_all([msg(None), msg(None), msg("m-1")])
    db_session.flush()
    assert _violates(db_session, msg("m-1")) == "uq_provider_messages_provider_message_id"


def test_one_unauthenticated_flag_per_provider_window(db_session):
    window = clock.now().replace(minute=0, second=0, microsecond=0)
    db_session.add(ReconciliationFlag(provider="BANK", reason="UNAUTHENTICATED",
                                      window_start=window))
    db_session.flush()
    assert _violates(db_session, ReconciliationFlag(provider="BANK", reason="UNAUTHENTICATED",
                                                    window_start=window)) == \
        "uq_reconciliation_flags_unauth_window"


def test_constraint_violation_maps_to_409_code(db_session, escrow):
    app = FastAPI()
    errors.install_error_handlers(app)

    @app.get("/x")
    def x():
        db_session.add(_attempt(escrow))
        db_session.flush()
        db_session.add(_attempt(escrow))
        db_session.flush()

    with db_session.begin_nested():
        r = TestClient(app, raise_server_exceptions=False).get("/x")
    assert r.status_code == 409 and r.json()["code"] == "ATTEMPT_ACTIVE"
