"""T156 — payment failure scenarios end to end (SC-004): HTTP through EPS, real adapters,
live simulated providers (real HTTP, real signatures), callbacks back into EPS."""

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core import clock
from app.modules.payments import sweeper
from app.modules.payments.models import PaymentAttempt, ReconciliationFlag
from tests.e2e.flow import actor, current_reference, provider_act
from tests.factories import make_admin, make_escrow, make_user

pytestmark = pytest.mark.slow


@pytest.fixture
def people(app_instance, client, db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    admin = make_admin(db_session, permissions=("RECONCILE",))
    db_session.commit()
    return {"buyer": buyer, "seller": seller,
            "B": actor(app_instance, buyer), "S": actor(app_instance, seller),
            "A": actor(app_instance, admin)}


def _awaiting_funding(db_session, people):
    e = make_escrow(db_session, buyer=people["buyer"], seller=people["seller"],
                    state="AWAITING_FUNDING")
    db_session.commit()
    return str(e.id)


def _fund(people, eid, provider="BANK"):
    r = people["B"].post(f"/escrows/{eid}/funding", json={"provider": provider,
                                                          "terms_confirmed": True})
    assert r.status_code == 202, r.text
    return current_reference(r.json())


def _attempts(db_session, eid):
    db_session.expire_all()
    return db_session.scalars(select(PaymentAttempt).where(
        PaymentAttempt.escrow_id == eid).order_by(PaymentAttempt.created_at)).all()


def test_funding_timeout_unknown_then_late_success(db_session, people, live_providers):
    eid = _awaiting_funding(db_session, people)
    live_providers.put("/control/providers/bank/dispatch-mode", json={"mode": "TIMEOUT"})
    try:
        ref = _fund(people, eid)
    finally:
        live_providers.put("/control/providers/bank/dispatch-mode", json={"mode": "NORMAL"})
    e = people["B"].escrow(eid)
    assert e["state"] == "FUNDING_PENDING"
    assert e["payment_status"]["current_attempt"]["status"] == "UNKNOWN"  # never FAILED
    assert people["B"].post(f"/escrows/{eid}/cancel", json={"reason": "x"}).json()["code"] == \
        "FUNDING_UNRESOLVED"
    out = provider_act(live_providers, ref, "succeed")  # the late result arrives
    assert out["callback"]["response"]["outcome"] == "APPLIED"
    assert people["B"].escrow(eid)["state"] == "HELD"


def test_funding_failed_then_refund_via_gateway(db_session, people, live_providers):
    eid = _awaiting_funding(db_session, people)
    provider_act(live_providers, _fund(people, eid, "BANK"), "fail")
    e = people["B"].escrow(eid)
    assert e["state"] == "AWAITING_FUNDING" and "FUND" in e["allowed_actions"]
    provider_act(live_providers, _fund(people, eid, "GATEWAY"), "succeed")
    e = people["B"].escrow(eid)
    assert (e["state"], e["funding_provider"]) == ("HELD", "GATEWAY")
    statuses = [(a.provider, a.status) for a in _attempts(db_session, eid)]
    assert statuses == [("BANK", "FAILED"), ("GATEWAY", "SUCCEEDED")]


def _delivered(db_session, people, control, provider="BANK"):
    eid = _awaiting_funding(db_session, people)
    provider_act(control, _fund(people, eid, provider), "succeed")
    r = people["S"].post(f"/escrows/{eid}/delivery", data={"explanation": "delivered"})
    assert r.status_code == 200, r.text
    return eid


def test_release_failed_then_retry_released(db_session, people, live_providers):
    eid = _delivered(db_session, people, live_providers)
    r = people["B"].post(f"/escrows/{eid}/release")
    assert r.status_code == 202
    ref = current_reference(r.json())
    provider_act(live_providers, ref, "fail")
    e = people["B"].escrow(eid)
    assert e["state"] == "RELEASE_PENDING" and e["allowed_actions"] == []  # direction locked
    failed = next(a for a in _attempts(db_session, eid) if a.reference == ref)
    r = people["A"].post(f"/admin/payment-attempts/{failed.id}/retry", json={"reason": "bank down"})
    assert r.status_code == 202, r.text
    provider_act(live_providers, r.json()["reference"], "succeed")
    assert people["B"].escrow(eid)["state"] == "RELEASED"
    kinds = [(a.kind, a.status) for a in _attempts(db_session, eid)]
    assert kinds == [("FUNDING", "SUCCEEDED"), ("RELEASE", "FAILED"), ("RELEASE", "SUCCEEDED")]


def test_refund_unknown_then_status_query_refunded(db_session, people, live_providers):
    eid = _delivered(db_session, people, live_providers, "GATEWAY")
    pid = people["S"].post(f"/escrows/{eid}/refund-proposals",
                           json={"reason": "cannot"}).json()["id"]
    r = people["B"].post(f"/escrows/{eid}/refund-proposals/{pid}/response",
                         json={"decision": "ACCEPT"})
    ref = current_reference(r.json())
    provider_act(live_providers, ref, "succeed?hold=true")  # money moved, callback lost
    attempt = next(a for a in _attempts(db_session, eid) if a.reference == ref)
    db_session.execute(update(PaymentAttempt).where(PaymentAttempt.id == attempt.id)
                       .values(status="UNKNOWN"))
    db_session.commit()
    body = people["A"].post(f"/admin/payment-attempts/{attempt.id}/status-query").json()
    assert (body["outcome"], body["escrow_state"]) == ("APPLIED", "REFUNDED")
    out = provider_act(live_providers, ref, "deliver-held")  # the lost callback finally arrives
    assert out["callback"]["response"]["outcome"] == "DUPLICATE"
    assert people["B"].escrow(eid)["state"] == "REFUNDED"


def test_contradiction_after_cancellation_stays_flagged(db_session, people, live_providers):
    eid = _awaiting_funding(db_session, people)
    ref = _fund(people, eid)
    provider_act(live_providers, ref, "fail")
    cancel = people["B"].post(f"/escrows/{eid}/cancel", json={"reason": "giving up"})
    assert cancel.status_code == 200
    out = provider_act(live_providers, ref, "send-contradiction")
    assert out["callback"]["response"]["outcome"] == "CONTRADICTION"
    assert people["B"].escrow(eid)["state"] == "CANCELLED"
    flags = people["A"].get("/admin/reconciliation-flags", params={"status": "OPEN"}).json()
    assert [(f["attempt_reference"], f["reason"]) for f in flags] == [(ref, "CONTRADICTION")]


def test_duplicate_callbacks_never_double_credit(db_session, people, live_providers):
    eid = _awaiting_funding(db_session, people)
    ref = _fund(people, eid)
    outcomes = [provider_act(live_providers, ref, a)["callback"]["response"]["outcome"]
                for a in ("succeed", "resend", "resend-new-id", "resend")]
    assert outcomes == ["APPLIED", "DUPLICATE", "DUPLICATE", "DUPLICATE"]
    assert [a.status for a in _attempts(db_session, eid)] == ["SUCCEEDED"]
    assert people["B"].escrow(eid)["state"] == "HELD"


def test_unanswered_attempt_sweeper_unknown_then_query_applies_once(db_session, people,
                                                                    live_providers):
    eid = _awaiting_funding(db_session, people)
    ref = _fund(people, eid)  # accepted by the Bank, which never answers
    attempt = _attempts(db_session, eid)[0]
    db_session.execute(update(PaymentAttempt).where(PaymentAttempt.id == attempt.id)
                       .values(created_at=clock.now() - timedelta(minutes=10)))
    db_session.commit()
    assert sweeper.run_once(db_session) >= 1
    db_session.commit()
    assert people["B"].escrow(eid)["payment_status"]["current_attempt"]["status"] == "UNKNOWN"
    provider_act(live_providers, ref, "succeed?hold=true")
    first = people["A"].post(f"/admin/payment-attempts/{attempt.id}/status-query").json()
    second = people["A"].post(f"/admin/payment-attempts/{attempt.id}/status-query").json()
    assert (first["outcome"], second["outcome"]) == ("APPLIED", "DUPLICATE")
    assert people["B"].escrow(eid)["state"] == "HELD"
    assert db_session.scalars(select(ReconciliationFlag)).all() == []

