"""T105 — U8 Accept/Reject Refund Proposal (+ P3): U8-AC1…AC5, FR-041–FR-043."""

import pytest
from sqlalchemy import select

from app.modules.payments import confirmation
from app.modules.payments.models import PaymentAttempt
from app.modules.users import service as users
from tests.factories import force_state, login, make_escrow, make_user, result_for


def _setup(db_session, state="HELD", funding_provider="BANK"):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller,
                         funding_provider=funding_provider)
    force_state(db_session, escrow, state, funding_provider=funding_provider)
    return buyer, seller, escrow


def _propose(client, csrf, escrow):
    return client.post(f"/api/v1/escrows/{escrow.id}/refund-proposals",
                       json={"reason": "Not as described"},
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": "propose-0001"}
                       ).json()["id"]


def _respond(client, csrf, escrow, pid, decision, key="respond-0001"):
    return client.post(f"/api/v1/escrows/{escrow.id}/refund-proposals/{pid}/response",
                       json={"decision": decision},
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


@pytest.mark.parametrize("funding_provider", ["BANK", "GATEWAY"])
@pytest.mark.parametrize("state", ["HELD", "DELIVERED"])
def test_accept_reserves_refund_to_original_source(client, db_session, fake_providers,
                                                   funding_provider, state):
    buyer, seller, escrow = _setup(db_session, state, funding_provider)
    pid = _propose(client, login(client, seller), escrow)
    r = _respond(client, login(client, buyer), escrow, pid, "ACCEPT")
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["state"] == "REFUND_PENDING" and body["refund_proposal"]["status"] == "APPROVED"
    attempt = db_session.scalars(select(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id)).one()
    assert (attempt.kind, attempt.provider, attempt.counterparty_ref) == (
        "REFUND", funding_provider, escrow.funding_source_ref)
    if funding_provider == "BANK":
        assert attempt.counterparty_ref == users.payout_destination(db_session,
                                                                    buyer.id).account_ref
    assert len(fake_providers[funding_provider].dispatched) == 1
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "APPLIED"
    assert client.get(f"/api/v1/escrows/{escrow.id}").json()["state"] == "REFUNDED"


def test_reject_makes_no_payment_and_restores_actions(client, db_session):
    buyer, seller, escrow = _setup(db_session)
    pid = _propose(client, login(client, buyer), escrow)
    r = _respond(client, login(client, seller), escrow, pid, "REJECT")
    assert r.status_code == 200
    assert r.json()["refund_proposal"]["status"] == "REJECTED"
    assert r.json()["allowed_actions"] == ["RECORD_DELIVERY", "PROPOSE_REFUND", "OPEN_DISPUTE"]
    assert db_session.scalars(select(PaymentAttempt)).all() == []


def test_self_approval_forbidden(client, db_session):
    buyer, _, escrow = _setup(db_session)
    csrf = login(client, buyer)
    pid = _propose(client, csrf, escrow)
    r = _respond(client, csrf, escrow, pid, "ACCEPT")
    assert r.status_code == 403 and r.json()["code"] == "SELF_APPROVAL"


def test_stale_responses(client, db_session, frozen_clock):
    buyer, seller, escrow = _setup(db_session)
    csrf_b = login(client, buyer)
    pid = _propose(client, csrf_b, escrow)
    client.post(f"/api/v1/escrows/{escrow.id}/refund-proposals/{pid}/withdraw",
                headers={"X-CSRF-Token": csrf_b, "Idempotency-Key": "withdraw-0001"})
    r = _respond(client, login(client, seller), escrow, pid, "ACCEPT")
    assert r.status_code == 409 and r.json()["code"] == "PROPOSAL_NOT_PENDING"


def test_repeated_response_returns_recorded_result(client, db_session):
    buyer, seller, escrow = _setup(db_session)
    pid = _propose(client, login(client, seller), escrow)
    csrf = login(client, buyer)
    first = _respond(client, csrf, escrow, pid, "ACCEPT")
    again = _respond(client, csrf, escrow, pid, "ACCEPT")
    assert again.headers.get("Idempotent-Replayed") == "true" and again.json() == first.json()
    assert len(db_session.scalars(select(PaymentAttempt)).all()) == 1
    opposite = _respond(client, csrf, escrow, pid, "REJECT", key="respond-0002")
    assert opposite.status_code == 409


def test_refund_pending_blocks_release(client, db_session):
    buyer, seller, escrow = _setup(db_session, "DELIVERED")
    pid = _propose(client, login(client, seller), escrow)
    csrf = login(client, buyer)
    _respond(client, csrf, escrow, pid, "ACCEPT")
    r = client.post(f"/api/v1/escrows/{escrow.id}/release",
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "release-0001"})
    assert r.status_code == 409 and r.json()["code"] == "PAYOUT_RESERVED"


def test_unknown_proposal_is_404(client, db_session):
    import uuid

    buyer, _, escrow = _setup(db_session)
    r = _respond(client, login(client, buyer), escrow, uuid.uuid4(), "ACCEPT")
    assert r.status_code == 404
