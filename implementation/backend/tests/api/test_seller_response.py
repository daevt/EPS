"""T058 — S1 Accept/Reject Escrow Terms: S1-AC1…AC6."""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.modules.audit.models import AuditLog
from app.modules.escrow import repository
from app.modules.notifications.models import Notification
from tests.factories import login, make_escrow, make_user


@pytest.fixture
def setup(client, db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    return buyer, seller, escrow


def _respond(client, csrf, escrow, decision, reason=None, key="s1-key-0001"):
    body = {"decision": decision}
    if reason is not None:
        body["reason"] = reason
    return client.post(f"/api/v1/escrows/{escrow.id}/seller-response", json=body,
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


def test_accept_locks_terms_and_awaits_funding(client, db_session, setup, frozen_clock):
    buyer, seller, escrow = setup
    csrf = login(client, seller)
    r = _respond(client, csrf, escrow, "ACCEPT")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["state"] == "AWAITING_FUNDING" and body["terms_locked_at"] is not None
    assert body["allowed_actions"] == []  # Seller has nothing to do now
    events = db_session.scalars(select(AuditLog.event_type).where(
        AuditLog.escrow_id == escrow.id).order_by(AuditLog.id)).all()
    assert events[-1] == "TERMS_ACCEPTED"
    assert db_session.scalars(select(Notification).where(
        Notification.recipient_id == buyer.id)).one().type == "ESCROW_STATE_CHANGED"


def test_reject_cancels_with_reason(client, db_session, setup):
    _, seller, escrow = setup
    csrf = login(client, seller)
    assert _respond(client, csrf, escrow, "REJECT").json()["code"] == "REASON_REQUIRED"
    r = _respond(client, csrf, escrow, "REJECT", "Price too low", key="s1-key-0002")
    assert r.status_code == 200 and r.json()["state"] == "CANCELLED"
    db_session.refresh(escrow)
    assert (escrow.cancel_reason, escrow.cancelled_by) == ("Price too low", "SELLER")
    row = db_session.scalars(select(AuditLog).where(AuditLog.escrow_id == escrow.id)
                             .order_by(AuditLog.id.desc())).first()
    assert row.event_type == "ESCROW_CANCELLED"
    assert row.details["cancellation"] == "SELLER_REJECTED"


def test_non_participant_gets_404(client, db_session, setup):
    _, _, escrow = setup
    csrf = login(client, make_user(db_session))
    r = _respond(client, csrf, escrow, "ACCEPT")
    assert r.status_code == 404
    assert db_session.scalars(select(AuditLog).where(AuditLog.event_type == "ACCESS_DENIED"))


def test_buyer_cannot_respond(client, db_session, setup):
    buyer, _, escrow = setup
    csrf = login(client, buyer)
    r = _respond(client, csrf, escrow, "ACCEPT")
    assert r.status_code == 403 and r.json()["code"] == "NOT_SELLER"


def test_stale_response_after_buyer_cancelled(client, db_session, setup):
    _, seller, escrow = setup
    from tests.factories import force_state

    force_state(db_session, escrow, "CANCELLED")
    csrf = login(client, seller)
    r = _respond(client, csrf, escrow, "ACCEPT")
    assert r.status_code == 409 and r.json()["code"] == "INVALID_STATE"


def test_repeat_identical_replays_and_opposite_is_rejected(client, db_session, setup):
    _, seller, escrow = setup
    csrf = login(client, seller)
    first = _respond(client, csrf, escrow, "ACCEPT")
    again = _respond(client, csrf, escrow, "ACCEPT")
    assert again.headers.get("Idempotent-Replayed") == "true"
    assert again.json() == first.json()
    opposite = _respond(client, csrf, escrow, "REJECT", "changed mind", key="s1-key-0003")
    assert opposite.status_code == 409 and opposite.json()["code"] == "INVALID_STATE"


def test_accepted_terms_cannot_be_edited(client, db_session, setup):
    _, seller, escrow = setup
    csrf = login(client, seller)
    _respond(client, csrf, escrow, "ACCEPT")
    assert repository.terms_of(db_session, escrow.id).locked_at is not None
    with pytest.raises(DBAPIError), db_session.begin_nested():
        db_session.execute(text("UPDATE escrow_terms SET acceptance_criteria = 'new'"))
