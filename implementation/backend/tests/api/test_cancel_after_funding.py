"""T085 — B2-AC2 and P1-AC2 follow-ups: cancel blocked while funding is unresolved,
allowed after a confirmed failure; re-funding after failure creates a new attempt (AS-5)."""

import pytest
from sqlalchemy import select

from app.modules.payments import confirmation
from app.modules.payments.models import PaymentAttempt
from tests.factories import login, make_escrow, make_user, result_for


@pytest.fixture
def funded(client, db_session):
    buyer = make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, state="AWAITING_FUNDING")
    csrf = login(client, buyer)
    client.post(f"/api/v1/escrows/{escrow.id}/funding",
                json={"provider": "BANK", "terms_confirmed": True},
                headers={"X-CSRF-Token": csrf, "Idempotency-Key": "fund-a-0001"})
    attempt = db_session.scalars(select(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id)).one()
    return escrow, attempt, csrf


def _cancel(client, csrf, escrow, key):
    return client.post(f"/api/v1/escrows/{escrow.id}/cancel", json={"reason": "stop"},
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


@pytest.mark.parametrize("attempt_status", ["PENDING", "UNKNOWN"])
def test_cancel_rejected_while_funding_unresolved(client, db_session, funded, attempt_status):
    escrow, attempt, csrf = funded
    if attempt_status == "UNKNOWN":
        attempt.status = "UNKNOWN"
        db_session.flush()
    r = _cancel(client, csrf, escrow, "cancel-k-0001")
    assert r.status_code == 409 and r.json()["code"] == "FUNDING_UNRESOLVED"


def test_cancel_allowed_after_confirmed_failure(client, db_session, funded):
    escrow, attempt, csrf = funded
    confirmation.apply(db_session, result_for(attempt, "FAILED"))
    detail = client.get(f"/api/v1/escrows/{escrow.id}").json()
    assert detail["state"] == "AWAITING_FUNDING"
    assert set(detail["allowed_actions"]) == {"CANCEL", "FUND"}
    r = _cancel(client, csrf, escrow, "cancel-k-0002")
    assert r.status_code == 200 and r.json()["state"] == "CANCELLED"


def test_refund_after_failure_creates_new_attempt_with_either_provider(client, db_session, funded,
                                                                        fake_providers):
    escrow, attempt, csrf = funded
    confirmation.apply(db_session, result_for(attempt, "FAILED"))
    r = client.post(f"/api/v1/escrows/{escrow.id}/funding",
                    json={"provider": "GATEWAY", "terms_confirmed": True},
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "fund-b-0001"})
    assert r.status_code == 202
    attempts = db_session.scalars(select(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id).order_by(PaymentAttempt.created_at)).all()
    assert [(a.provider, a.status) for a in attempts] == [("BANK", "FAILED"),
                                                          ("GATEWAY", "PENDING")]
    assert len(fake_providers["GATEWAY"].dispatched) == 1
