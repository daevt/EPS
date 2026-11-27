"""T116 — A1 Review and Resolve Dispute (+ P2/P3): A1-AC1…AC8, FR-053, FR-054, FR-081."""

import uuid

import pytest
from sqlalchemy import func, select

from app.modules.audit.models import AuditLog
from app.modules.disputes.models import Dispute, DisputeDecision
from app.modules.notifications.models import Notification
from app.modules.payments import confirmation
from app.modules.payments.models import PaymentAttempt
from tests.factories import (
    add_dispute_evidence_via_service,
    force_state,
    login,
    make_admin,
    make_escrow,
    make_merchant_client,
    make_user,
    open_dispute_via_service,
    record_delivery_via_service,
    result_for,
)


def _disputed(db_session, state="HELD", funding_provider="BANK"):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller,
                         funding_provider=funding_provider)
    force_state(db_session, escrow, "HELD", funding_provider=funding_provider)
    if state == "DELIVERED":
        record_delivery_via_service(db_session, escrow, seller)
    dispute = open_dispute_via_service(db_session, escrow, buyer, explanation="proof")
    return buyer, seller, escrow, dispute


def _decide(client, csrf, dispute, outcome="RELEASE", reason="Delivery proven",
            revision=1, key="decision-0001", **extra):
    return client.post(f"/api/v1/admin/disputes/{dispute.id}/decision",
                       json={"outcome": outcome, "reason": reason,
                             "reviewed_revision": revision, **extra},
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


def _attempts(db_session, escrow):
    return db_session.scalars(select(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id)).all()


@pytest.fixture
def admin_csrf(client, db_session):
    return login(client, make_admin(db_session, permissions=("DISPUTE_RESOLVE",)))


@pytest.mark.parametrize("state", ["HELD", "DELIVERED"])
def test_release_decision_reserves_bank_payout_to_seller(client, db_session, fake_providers,
                                                         admin_csrf, state):
    buyer, seller, escrow, dispute = _disputed(db_session, state)
    r = _decide(client, admin_csrf, dispute)
    assert r.status_code == 202, r.text
    assert r.json()["state"] == "RELEASE_PENDING" and r.json()["dispute"]["status"] == "RESOLVED"
    (attempt,) = _attempts(db_session, escrow)
    assert (attempt.kind, attempt.provider, attempt.counterparty_ref) == (
        "RELEASE", "BANK", escrow.seller_destination_ref)
    assert fake_providers["BANK"].dispatched[0].eps_reference == attempt.reference
    db_session.refresh(dispute)
    assert dispute.status == "RESOLVED" and dispute.resolved_at is not None
    decision = db_session.scalars(select(DisputeDecision)).one()
    assert (decision.outcome, decision.reason, decision.reviewed_revision) == (
        "RELEASE", "Delivery proven", 1)
    resolved = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "DISPUTE_RESOLVED")).one()
    assert resolved.reason == "Delivery proven" and resolved.actor_type == "ADMIN"
    for party in (buyer, seller):
        assert db_session.scalars(select(Notification).where(
            Notification.recipient_id == party.id,
            Notification.type == "DISPUTE_RESOLVED")).one()
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "APPLIED"
    login(client, buyer)
    assert client.get(f"/api/v1/escrows/{escrow.id}").json()["state"] == "RELEASED"


@pytest.mark.parametrize("funding_provider", ["BANK", "GATEWAY"])
def test_refund_decision_goes_to_original_source(client, db_session, fake_providers,
                                                 admin_csrf, funding_provider):
    _, _, escrow, dispute = _disputed(db_session, "DELIVERED", funding_provider)
    r = _decide(client, admin_csrf, dispute, outcome="REFUND", reason="Not as described")
    assert r.status_code == 202 and r.json()["state"] == "REFUND_PENDING"
    (attempt,) = _attempts(db_session, escrow)
    assert (attempt.kind, attempt.provider, attempt.counterparty_ref) == (
        "REFUND", funding_provider, escrow.funding_source_ref)
    assert len(fake_providers[funding_provider].dispatched) == 1
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "APPLIED"
    db_session.refresh(escrow)
    assert escrow.state == "REFUNDED"


def test_stale_revision_then_success(client, db_session, admin_csrf):  # A1-AC2
    _, seller, escrow, dispute = _disputed(db_session)
    add_dispute_evidence_via_service(db_session, dispute, seller, "Late counter-evidence")
    r = _decide(client, admin_csrf, dispute, revision=1)
    assert r.status_code == 409 and r.json()["code"] == "STALE_EVIDENCE_REVISION"
    assert _attempts(db_session, escrow) == []
    review = client.get(f"/api/v1/admin/disputes/{dispute.id}").json()
    assert review["dispute"]["evidence_revision"] == 2
    assert review["dispute"]["evidence"][-1]["explanation"] == "Late counter-evidence"
    r = _decide(client, admin_csrf, dispute, revision=2, key="decision-0002")
    assert r.status_code == 202


@pytest.mark.parametrize("reason", ["", "   "])
def test_reason_required(client, db_session, admin_csrf, reason):  # A1-AC3
    _, _, escrow, dispute = _disputed(db_session)
    r = _decide(client, admin_csrf, dispute, reason=reason)
    assert r.status_code == 422
    assert db_session.scalar(select(func.count()).select_from(DisputeDecision)) == 0


def test_single_decision(client, db_session, fake_providers, admin_csrf):  # A1-AC4
    _, _, escrow, dispute = _disputed(db_session)
    first = _decide(client, admin_csrf, dispute)
    replay = _decide(client, admin_csrf, dispute)
    assert replay.headers.get("Idempotent-Replayed") == "true"
    assert replay.json() == first.json()
    same = _decide(client, admin_csrf, dispute, key="decision-0002")
    assert same.status_code == 202 and same.json()["state"] == "RELEASE_PENDING"
    conflicting = _decide(client, admin_csrf, dispute, outcome="REFUND", key="decision-0003")
    assert conflicting.status_code == 409 and conflicting.json()["code"] == "DISPUTE_RESOLVED"
    assert len(_attempts(db_session, escrow)) == 1
    assert len(fake_providers["BANK"].dispatched) == 1


@pytest.mark.parametrize("body", [{"outcome": "SPLIT"}, {"amount_vnd": 500},
                                  {"outcome": "PARTIAL_REFUND"}, {"appeal": True}])
def test_no_split_or_appeal(client, db_session, admin_csrf, body):  # A1-AC5
    _, _, _, dispute = _disputed(db_session)
    payload = {"outcome": "REFUND", "reason": "r", "reviewed_revision": 1, **body}
    r = client.post(f"/api/v1/admin/disputes/{dispute.id}/decision", json=payload,
                    headers={"X-CSRF-Token": admin_csrf, "Idempotency-Key": "decision-0001"})
    assert r.status_code == 422


def test_permission_checks(client, db_session, frozen_clock):  # A1-AC6
    buyer, seller, _, dispute = _disputed(db_session)
    r = _decide(client, login(client, buyer), dispute)
    assert r.status_code == 403 and r.json()["code"] == "PERMISSION_REQUIRED"
    frozen_clock.advance(seconds=30)
    csrf = login(client, make_admin(db_session, permissions=("AUDIT_VIEW", "POLICY_MANAGE")))
    assert _decide(client, csrf, dispute).status_code == 403
    assert client.get("/api/v1/admin/disputes").status_code == 403
    assert client.get(f"/api/v1/admin/disputes/{dispute.id}").status_code == 403
    client.cookies.clear()
    merchant, secret = make_merchant_client(db_session, seller=seller.user)
    assert client.get("/api/v1/admin/disputes", auth=(merchant.client_id, secret)
                      ).status_code == 401
    assert db_session.scalar(select(func.count()).select_from(DisputeDecision)) == 0
    assert db_session.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.event_type == "ADMIN_VIEWED")) == 0


@pytest.mark.parametrize("result", ["FAILED", "UNKNOWN"])
def test_direction_stays_locked_after_failed_or_unknown_payout(client, db_session,
                                                              admin_csrf, frozen_clock,
                                                              result):  # A1-AC7
    buyer, seller, escrow, dispute = _disputed(db_session, "DELIVERED")
    _decide(client, admin_csrf, dispute)
    (attempt,) = _attempts(db_session, escrow)
    if result == "FAILED":
        confirmation.apply(db_session, result_for(attempt, "FAILED"))
    else:
        attempt.status = "UNKNOWN"
        db_session.flush()
    opposite = _decide(client, admin_csrf, dispute, outcome="REFUND", key="decision-0002")
    assert opposite.status_code == 409 and opposite.json()["code"] == "DISPUTE_RESOLVED"
    frozen_clock.advance(seconds=30)
    csrf = login(client, buyer)
    r = client.post(f"/api/v1/escrows/{escrow.id}/refund-proposals", json={"reason": "x"},
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "propose-0001"})
    assert r.status_code == 409 and r.json()["code"] == "PAYOUT_RESERVED"
    r = client.post(f"/api/v1/escrows/{escrow.id}/dispute", data={"reason": "again"},
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "dispute-0009"})
    assert r.status_code == 409 and r.json()["code"] == "DISPUTE_EXISTS"
    detail = client.get(f"/api/v1/escrows/{escrow.id}").json()
    assert detail["state"] == "RELEASE_PENDING" and detail["allowed_actions"] == []
    kinds = {a.kind for a in _attempts(db_session, escrow)}
    assert kinds == {"RELEASE"}


def test_release_without_delivery_or_buyer_acceptance(client, db_session, admin_csrf):
    _, _, escrow, dispute = _disputed(db_session, "HELD")  # A1-AC8: no delivery recorded
    r = _decide(client, admin_csrf, dispute)
    assert r.status_code == 202 and r.json()["state"] == "RELEASE_PENDING"
    assert r.json()["delivery"] is None


def test_unknown_dispute_404(client, db_session, admin_csrf):
    r = client.post(f"/api/v1/admin/disputes/{uuid.uuid4()}/decision",
                    json={"outcome": "RELEASE", "reason": "r", "reviewed_revision": 0},
                    headers={"X-CSRF-Token": admin_csrf, "Idempotency-Key": "decision-0001"})
    assert r.status_code == 404
    assert client.get(f"/api/v1/admin/disputes/{uuid.uuid4()}").status_code == 404


# ----------------------------------------------------------------------------- worklist/review

def test_worklist_filter_and_admin_viewed_audit(client, db_session, admin_csrf):
    _, _, _, open_one = _disputed(db_session)
    _, _, _, resolved_one = _disputed(db_session)
    _decide(client, admin_csrf, resolved_one)
    all_ids = {d["id"] for d in client.get("/api/v1/admin/disputes").json()}
    assert {str(open_one.id), str(resolved_one.id)} <= all_ids
    open_ids = [d["id"] for d in client.get("/api/v1/admin/disputes?status=OPEN").json()]
    assert str(open_one.id) in open_ids and str(resolved_one.id) not in open_ids
    assert client.get("/api/v1/admin/disputes?status=BOGUS").status_code == 422
    viewed = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "ADMIN_VIEWED").order_by(AuditLog.id)).all()
    # one row per admin read request (the rejected BOGUS filter is recorded as attempted)
    assert [v.details["filters"] for v in viewed] == [{}, {"status": "OPEN"},
                                                      {"status": "BOGUS"}]
    assert viewed[1].details["permission"] == "DISPUTE_RESOLVE"
    assert viewed[1].correlation_id
    assert "evidence" not in str(viewed[1].details)  # no result data recorded


def test_review_contains_agreement_delivery_evidence_and_payments(client, db_session,
                                                                  admin_csrf):
    _, _, escrow, dispute = _disputed(db_session, "DELIVERED")
    review = client.get(f"/api/v1/admin/disputes/{dispute.id}")
    assert review.status_code == 200, review.text
    body = review.json()
    assert body["dispute"]["evidence_revision"] == 1
    assert body["escrow"]["reference"] == escrow.reference
    assert body["escrow"]["delivery"]["description"] == "Delivered as agreed"
    assert body["escrow"]["deliverable_description"]
    assert body["escrow"]["allowed_actions"] == []
    assert body["attempts"] == []
    viewed = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "ADMIN_VIEWED")).one()
    assert viewed.details["path"] == {"dispute_id": str(dispute.id)}


def test_dispute_detail_shows_decision(client, db_session, admin_csrf):
    buyer, _, _, dispute = _disputed(db_session)
    _decide(client, admin_csrf, dispute, outcome="REFUND", reason="No delivery")
    login(client, buyer)
    view = client.get(f"/api/v1/disputes/{dispute.id}").json()
    assert view["status"] == "RESOLVED"
    assert view["decision"]["outcome"] == "REFUND" and view["decision"]["reason"] == "No delivery"
    assert db_session.get(Dispute, dispute.id).status == "RESOLVED"
