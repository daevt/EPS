"""T104 — U7 Propose/Withdraw Full Refund: U7-AC1…AC8."""

import pytest
from sqlalchemy import func, select

from app.modules.audit.models import AuditLog
from app.modules.notifications.models import Notification
from app.modules.payments.models import PaymentAttempt
from tests.factories import (
    force_state,
    login,
    make_escrow,
    make_user,
    record_delivery_via_service,
)


@pytest.fixture
def setup(db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    force_state(db_session, escrow, "HELD")
    return buyer, seller, escrow


def _propose(client, csrf, escrow, reason="Item damaged", key="propose-0001", **extra):
    return client.post(f"/api/v1/escrows/{escrow.id}/refund-proposals",
                       json={"reason": reason, **extra},
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


def _withdraw(client, csrf, escrow, pid, key="withdraw-0001"):
    return client.post(f"/api/v1/escrows/{escrow.id}/refund-proposals/{pid}/withdraw",
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


@pytest.mark.parametrize("proposer", ["buyer", "seller"])
def test_either_party_can_propose(client, db_session, setup, proposer):
    buyer, seller, escrow = setup
    actor, counterpart = (buyer, seller) if proposer == "buyer" else (seller, buyer)
    r = _propose(client, login(client, actor), escrow)
    assert r.status_code == 201, r.text
    assert (r.json()["status"], r.json()["proposer_role"]) == ("PENDING", proposer.upper())
    assert db_session.scalars(select(Notification).where(
        Notification.recipient_id == counterpart.id,
        Notification.type == "REFUND_PROPOSED")).one()
    assert "REFUND_PROPOSED" in db_session.scalars(select(AuditLog.event_type)).all()
    assert db_session.scalar(select(func.count()).select_from(PaymentAttempt)) == 0


def test_only_one_pending_proposal(client, db_session, setup):
    buyer, seller, escrow = setup
    _propose(client, login(client, buyer), escrow)
    r = _propose(client, login(client, seller), escrow, key="propose-0002")
    assert r.status_code == 409 and r.json()["code"] == "PROPOSAL_PENDING"


def test_pending_proposal_blocks_delivery_and_release_actions(client, db_session, setup):
    buyer, seller, escrow = setup
    _propose(client, login(client, buyer), escrow)
    login(client, seller)
    assert client.get(f"/api/v1/escrows/{escrow.id}").json()["allowed_actions"] == [
        "RESPOND_REFUND", "OPEN_DISPUTE"]


def test_withdraw_by_proposer_restores_actions_and_keeps_delivery(client, db_session, setup):
    buyer, seller, escrow = setup
    record_delivery_via_service(db_session, escrow, seller)
    csrf = login(client, buyer)
    pid = _propose(client, csrf, escrow).json()["id"]
    r = _withdraw(client, csrf, escrow, pid)
    assert r.status_code == 200 and r.json()["status"] == "WITHDRAWN"
    detail = client.get(f"/api/v1/escrows/{escrow.id}").json()
    assert detail["state"] == "DELIVERED" and detail["delivery"] is not None
    assert detail["allowed_actions"] == ["CONFIRM_RELEASE", "PROPOSE_REFUND", "OPEN_DISPUTE"]
    assert detail["refund_proposal"]["status"] == "WITHDRAWN"


def test_counterpart_cannot_withdraw(client, db_session, setup):
    buyer, seller, escrow = setup
    pid = _propose(client, login(client, buyer), escrow).json()["id"]
    r = _withdraw(client, login(client, seller), escrow, pid)
    assert r.status_code == 403 and r.json()["code"] == "NOT_PROPOSER"


def test_withdraw_after_final_is_rejected(client, db_session, setup):
    buyer, _, escrow = setup
    csrf = login(client, buyer)
    pid = _propose(client, csrf, escrow).json()["id"]
    _withdraw(client, csrf, escrow, pid)
    r = _withdraw(client, csrf, escrow, pid, key="withdraw-0002")
    assert r.status_code == 409 and r.json()["code"] == "PROPOSAL_NOT_PENDING"


@pytest.mark.parametrize("state,code", [("AWAITING_FUNDING", "INVALID_STATE"),
                                        ("FUNDING_PENDING", "INVALID_STATE"),
                                        ("RELEASE_PENDING", "PAYOUT_RESERVED"),
                                        ("REFUNDED", "INVALID_STATE")])
def test_invalid_states(client, db_session, setup, state, code):
    buyer, _, escrow = setup
    force_state(db_session, escrow, state)
    r = _propose(client, login(client, buyer), escrow)
    assert r.status_code == 409 and r.json()["code"] == code


def test_repeat_replays(client, db_session, setup):
    buyer, _, escrow = setup
    csrf = login(client, buyer)
    first = _propose(client, csrf, escrow)
    again = _propose(client, csrf, escrow)
    assert again.headers.get("Idempotent-Replayed") == "true" and again.json() == first.json()


def test_full_refund_only(client, db_session, setup):
    buyer, _, escrow = setup
    r = _propose(client, login(client, buyer), escrow, amount_vnd=1000)
    assert r.status_code == 422  # no amount field exists: partial refunds impossible


def test_reproposal_allowed_after_withdraw_and_reject(client, db_session, setup):
    buyer, seller, escrow = setup
    csrf_b = login(client, buyer)
    pid = _propose(client, csrf_b, escrow).json()["id"]
    _withdraw(client, csrf_b, escrow, pid)
    pid2 = _propose(client, csrf_b, escrow, key="propose-0003").json()["id"]
    csrf_s = login(client, seller)
    client.post(f"/api/v1/escrows/{escrow.id}/refund-proposals/{pid2}/response",
                json={"decision": "REJECT"},
                headers={"X-CSRF-Token": csrf_s, "Idempotency-Key": "respond-0001"})
    r = _propose(client, csrf_s, escrow, key="propose-0004")
    assert r.status_code == 201 and r.json()["proposer_role"] == "SELLER"


def test_stranger_gets_404(client, db_session, setup):
    _, _, escrow = setup
    assert _propose(client, login(client, make_user(db_session)), escrow).status_code == 404
