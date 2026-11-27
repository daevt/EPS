"""T059 — B2 Cancel Unfunded Escrow: B2-AC1, AC3, AC5 (AC2/AC4 in Phase 4 and T154)."""

import pytest
from sqlalchemy import func, select

from app.modules.audit.models import AuditLog
from tests.factories import force_state, login, make_escrow, make_user


@pytest.fixture
def setup(db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    return buyer, seller, make_escrow(db_session, buyer=buyer, seller=seller)


def _cancel(client, csrf, escrow, reason="no longer needed", key="b2-key-0001"):
    return client.post(f"/api/v1/escrows/{escrow.id}/cancel", json={"reason": reason},
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


@pytest.mark.parametrize("state", ["AWAITING_SELLER", "AWAITING_FUNDING"])
def test_buyer_cancels_unfunded_escrow(client, db_session, setup, state):
    buyer, _, escrow = setup
    if state != "AWAITING_SELLER":
        force_state(db_session, escrow, state)
    csrf = login(client, buyer)
    r = _cancel(client, csrf, escrow)
    assert r.status_code == 200 and r.json()["state"] == "CANCELLED"
    assert r.json()["allowed_actions"] == []
    db_session.refresh(escrow)
    assert (escrow.cancelled_by, escrow.cancel_reason) == ("BUYER", "no longer needed")


def test_repeat_with_different_key_returns_same_result_without_new_audit(client, db_session,
                                                                         setup):
    buyer, _, escrow = setup
    csrf = login(client, buyer)
    first = _cancel(client, csrf, escrow)
    count = lambda: db_session.scalar(select(func.count()).select_from(AuditLog).where(  # noqa: E731
        AuditLog.escrow_id == escrow.id, AuditLog.event_type == "ESCROW_CANCELLED"))
    assert count() == 1
    again = _cancel(client, csrf, escrow, reason="again", key="b2-key-0002")
    assert again.status_code == 200 and again.json()["state"] == "CANCELLED"
    assert again.json()["id"] == first.json()["id"]
    assert count() == 1


def test_cancel_after_seller_rejection_returns_cancelled(client, db_session, setup):
    buyer, _, escrow = setup
    force_state(db_session, escrow, "CANCELLED")
    csrf = login(client, buyer)
    assert _cancel(client, csrf, escrow).json()["state"] == "CANCELLED"


def test_seller_cannot_cancel(client, db_session, setup):
    _, seller, escrow = setup
    r = _cancel(client, login(client, seller), escrow)
    assert r.status_code == 403 and r.json()["code"] == "NOT_BUYER"


def test_non_participant_gets_404(client, db_session, setup):
    _, _, escrow = setup
    r = _cancel(client, login(client, make_user(db_session)), escrow)
    assert r.status_code == 404


def test_reason_required(client, db_session, setup):
    buyer, _, escrow = setup
    r = _cancel(client, login(client, buyer), escrow, reason="")
    assert r.status_code == 422


@pytest.mark.parametrize("state,code", [("FUNDING_PENDING", "FUNDING_UNRESOLVED"),
                                        ("HELD", "INVALID_STATE"),
                                        ("RELEASED", "INVALID_STATE")])
def test_cannot_cancel_once_funding_started(client, db_session, setup, state, code):
    buyer, _, escrow = setup
    force_state(db_session, escrow, state)
    r = _cancel(client, login(client, buyer), escrow)
    assert r.status_code == 409 and r.json()["code"] == code
