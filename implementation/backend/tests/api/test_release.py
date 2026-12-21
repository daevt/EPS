"""T103 — B4 Confirm Acceptance and Request Release (+ P2): B4-AC1…AC5, FR-015."""

import pytest
from sqlalchemy import func, select

from app.modules.payments import confirmation
from app.modules.payments.models import PaymentAttempt
from app.modules.refunds.models import RefundProposal
from tests.factories import (
    force_state,
    login,
    make_escrow,
    make_user,
    record_delivery_via_service,
    result_for,
)


@pytest.fixture
def delivered(db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    force_state(db_session, escrow, "HELD")
    record_delivery_via_service(db_session, escrow, seller)
    return buyer, seller, escrow


def _release(client, csrf, escrow, key="release-0001"):
    return client.post(f"/api/v1/escrows/{escrow.id}/release",
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


def _attempts(db_session, escrow):
    return db_session.scalars(select(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id)).all()


def test_release_reserves_and_dispatches_to_bank(client, db_session, delivered, fake_providers):
    buyer, _, escrow = delivered
    r = _release(client, login(client, buyer), escrow)
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["state"] == "RELEASE_PENDING" and body["payment_status"]["is_pending"]
    assert body["allowed_actions"] == []
    (attempt,) = _attempts(db_session, escrow)
    assert (attempt.kind, attempt.provider, attempt.counterparty_ref) == (
        "RELEASE", "BANK", escrow.seller_destination_ref)
    assert fake_providers["BANK"].dispatched[0].eps_reference == attempt.reference
    # P2: confirmed Bank settlement -> RELEASED
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "APPLIED"
    assert client.get(f"/api/v1/escrows/{escrow.id}").json()["state"] == "RELEASED"


def test_held_without_delivery_is_rejected(client, db_session):
    buyer = make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer)
    force_state(db_session, escrow, "HELD")
    r = _release(client, login(client, buyer), escrow)
    assert r.status_code == 409 and r.json()["code"] == "INVALID_STATE"


def test_blocked_by_pending_proposal(client, db_session, delivered):
    buyer, seller, escrow = delivered
    db_session.add(RefundProposal(escrow_id=escrow.id, proposer_id=seller.id,
                                  proposer_role="SELLER", reason="r", status="PENDING"))
    db_session.flush()
    r = _release(client, login(client, buyer), escrow)
    assert r.status_code == 409 and r.json()["code"] == "BLOCKED_BY_PROPOSAL"
    assert _attempts(db_session, escrow) == []


def test_seller_and_stranger_rejected(client, db_session, delivered):
    _, seller, escrow = delivered
    r = _release(client, login(client, seller), escrow)
    assert r.status_code == 403 and r.json()["code"] == "NOT_BUYER"
    assert _release(client, login(client, make_user(db_session)), escrow).status_code == 404


def test_repeat_returns_saved_decision_and_no_second_attempt(client, db_session, delivered,
                                                             fake_providers):
    buyer, _, escrow = delivered
    csrf = login(client, buyer)
    first = _release(client, csrf, escrow)
    again = _release(client, csrf, escrow)
    assert again.headers.get("Idempotent-Replayed") == "true" and again.json() == first.json()
    other_key = _release(client, csrf, escrow, key="release-0002")
    assert other_key.status_code == 409 and other_key.json()["code"] == "PAYOUT_RESERVED"
    assert len(_attempts(db_session, escrow)) == 1
    assert len(fake_providers["BANK"].dispatched) == 1


def test_failed_release_stays_reserved(client, db_session, delivered):
    buyer, _, escrow = delivered
    _release(client, login(client, buyer), escrow)
    (attempt,) = _attempts(db_session, escrow)
    confirmation.apply(db_session, result_for(attempt, "FAILED"))
    detail = client.get(f"/api/v1/escrows/{escrow.id}").json()
    assert detail["state"] == "RELEASE_PENDING"
    assert detail["payment_status"]["current_attempt"]["status"] == "FAILED"
    assert detail["allowed_actions"] == []
    assert db_session.scalar(select(func.count()).select_from(PaymentAttempt).where(
        PaymentAttempt.status == "SUCCEEDED")) == 0
