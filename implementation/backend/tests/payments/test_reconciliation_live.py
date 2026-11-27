"""T126 (end to end) — A5 against the live simulated providers: real adapters, real HTTP,
real signatures, real NOT_FOUND voiding (FR-032), callbacks back into EPS."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.modules.escrow import service as escrow_service
from app.modules.payments.models import PaymentAttempt
from tests.factories import (
    force_state,
    login,
    make_admin,
    make_escrow,
    make_user,
    principal_for,
    record_delivery_via_service,
)

pytestmark = pytest.mark.slow
BASE = "/api/v1/admin/payment-attempts"


def _iid(control, reference):
    return next(i["id"] for i in control.get("/control/instructions").json()
                if i["eps_reference"] == reference)


def test_unknown_funding_resolved_by_status_query(client, db_session, live_providers):
    buyer = make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, state="AWAITING_FUNDING")
    csrf = login(client, buyer)
    live_providers.put("/control/providers/bank/dispatch-mode", json={"mode": "TIMEOUT"})
    try:
        r = client.post(f"/api/v1/escrows/{escrow.id}/funding",
                        json={"provider": "BANK", "terms_confirmed": True},
                        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "fund-000001"})
        assert r.status_code == 202
    finally:
        live_providers.put("/control/providers/bank/dispatch-mode", json={"mode": "NORMAL"})
    attempt = db_session.scalars(select(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id)).one()
    db_session.refresh(attempt)
    assert attempt.status == "UNKNOWN"
    # The provider settles but its callback is held back (lost)
    live_providers.post(f"/control/instructions/{_iid(live_providers, attempt.reference)}"
                        "/succeed?hold=true")
    admin_csrf = login(client, make_admin(db_session, permissions=("RECONCILE",)))
    body = client.post(f"{BASE}/{attempt.id}/status-query",
                       headers={"X-CSRF-Token": admin_csrf,
                                "Idempotency-Key": "query-000001"}).json()
    assert (body["outcome"], body["escrow_state"]) == ("APPLIED", "HELD")


def test_not_found_payout_is_voided_then_retried_to_released(client, db_session,
                                                             live_providers):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    force_state(db_session, escrow, "HELD")
    record_delivery_via_service(db_session, escrow, seller)
    # Reserved but the instruction never reached the Bank (e.g. crash before dispatch)
    _, attempt_id = escrow_service.confirm_release(db_session, escrow.id,
                                                   principal_for(buyer))
    attempt = db_session.get(PaymentAttempt, attempt_id)
    attempt.created_at = clock.now() - timedelta(hours=1)
    db_session.flush()

    csrf = login(client, make_admin(db_session, permissions=("RECONCILE",)))
    body = client.post(f"{BASE}/{attempt.id}/status-query",
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": "query-000001"}
                       ).json()
    assert (body["provider_reported_status"], body["attempt"]["status"]) == ("NOT_FOUND",
                                                                            "FAILED")
    assert body["retry_allowed"] is True

    r = client.post(f"{BASE}/{attempt.id}/retry", json={"reason": "Bank never received it"},
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "retry-000001"})
    assert r.status_code == 202, r.text
    retry_ref = r.json()["reference"]
    instructions = live_providers.get("/control/instructions").json()
    assert [i["eps_reference"] for i in instructions] == [retry_ref]  # original stays void
    out = live_providers.post(f"/control/instructions/{_iid(live_providers, retry_ref)}"
                              "/succeed").json()
    assert out["callback"]["response"]["outcome"] == "APPLIED"
    db_session.refresh(escrow)
    assert escrow.state == "RELEASED"
