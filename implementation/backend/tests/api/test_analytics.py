"""T124 — A3 View Basic Analytics: A3-AC1…AC6, FR-071, SC-008."""

import pytest
from sqlalchemy import func, select

from app.modules.audit.models import AuditLog
from app.modules.escrow.models import STATES, Escrow
from app.modules.payments import confirmation
from app.modules.payments import service as payments
from tests.factories import force_state, login, make_admin, make_escrow, make_user, result_for

FROM, TO = "2026-11-23T00:00:00Z", "2026-11-24T00:00:00Z"
URL = "/api/v1/admin/analytics"


@pytest.fixture
def admin(client, db_session, frozen_clock):
    login(client, make_admin(db_session, permissions=("ANALYTICS_VIEW",)))


def _escrow(db_session, state, amount, transaction_type="GOODS"):
    e = make_escrow(db_session, amount_vnd=amount, transaction_type=transaction_type)
    force_state(db_session, e, state)
    return e


def _get(client, **params):
    return client.get(URL, params={"from": FROM, "to": TO, **params})


def test_totals_per_state_match_recorded_states(client, db_session, admin):  # AC1, AC5
    amounts = {"AWAITING_SELLER": 100, "FUNDING_PENDING": 2_000, "HELD": 30_000,
               "DELIVERED": 400_000, "RELEASE_PENDING": 5_000_000,
               "REFUND_PENDING": 60_000_000, "RELEASED": 700, "REFUNDED": 8_000,
               "CANCELLED": 90_000}
    for state, amount in amounts.items():
        _escrow(db_session, state, amount)
    _escrow(db_session, "HELD", 1, "SERVICES")
    r = _get(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["simulated"] is True and body["observed_at"]
    by_state = {row["state"]: (row["count"], row["amount_vnd"]) for row in body["by_state"]}
    assert set(by_state) == set(STATES)
    # recompute independently from the database
    for state in STATES:
        rows = db_session.scalars(select(Escrow).where(Escrow.state == state)).all()
        assert by_state[state] == (len(rows), sum(e.amount_vnd for e in rows))
    assert body["held_amount_vnd"] == 30_000 + 1 + 400_000 + 5_000_000 + 60_000_000
    assert body["pending_funding_amount_vnd"] == 2_000  # never counted as held (AC2)
    assert (body["released_amount_vnd"], body["refunded_amount_vnd"]) == (700, 8_000)


def test_transaction_type_filter(client, db_session, admin):
    _escrow(db_session, "HELD", 10)
    _escrow(db_session, "HELD", 20, "SERVICES")
    body = _get(client, transaction_type="SERVICES").json()
    assert body["held_amount_vnd"] == 20
    assert body["filters"]["transaction_type"] == "SERVICES"


def test_failed_reserved_payout_counted_once_in_held(client, db_session, admin,
                                                      fake_providers):  # AC2
    from app.modules.escrow import service as escrow_service

    buyer, seller = make_user(db_session), make_user(db_session)
    e = make_escrow(db_session, buyer=buyer, seller=seller, amount_vnd=777)
    force_state(db_session, e, "DELIVERED")
    escrow_service.lock_escrow(db_session, e.id)
    attempt = payments.reserve_release(db_session, e, trigger="B4", actor_type="USER",
                                       actor_id=buyer.id)
    force_state(db_session, e, "RELEASE_PENDING")
    confirmation.apply(db_session, result_for(attempt, "FAILED"))
    body = _get(client).json()
    assert body["held_amount_vnd"] == 777
    release_pending = next(r for r in body["by_state"] if r["state"] == "RELEASE_PENDING")
    assert release_pending == {"state": "RELEASE_PENDING", "count": 1, "amount_vnd": 777}


def test_period_filters_by_creation_time(client, db_session, admin, frozen_clock):
    _escrow(db_session, "HELD", 5)  # created 2026-11-23 09:00
    frozen_clock.advance(days=2)
    _escrow(db_session, "HELD", 7)  # created 2026-11-25: outside the window
    frozen_clock.advance(days=-2)  # keep the Admin session alive
    assert _get(client).json()["held_amount_vnd"] == 5
    later = client.get(URL, params={"from": "2026-11-25T00:00:00Z",
                                    "to": "2026-11-26T00:00:00Z"}).json()
    assert later["held_amount_vnd"] == 7


def test_empty_is_zero(client, db_session, admin):  # AC3
    body = _get(client).json()
    assert all(row["count"] == 0 and row["amount_vnd"] == 0 for row in body["by_state"])
    assert body["held_amount_vnd"] == body["pending_funding_amount_vnd"] == 0


@pytest.mark.parametrize("params", [{"from": TO, "to": FROM}, {"from": FROM, "to": FROM},
                                    {"from": "yesterday", "to": TO}, {"to": TO}])
def test_invalid_interval(client, db_session, admin, params):  # AC4
    r = client.get(URL, params=params)
    assert r.status_code == 422
    assert "by_state" not in r.text


def test_unauthorized(client, db_session, frozen_clock):  # AC4
    login(client, make_admin(db_session, permissions=("AUDIT_VIEW",)))
    assert _get(client).status_code == 403
    frozen_clock.advance(seconds=30)
    login(client, make_user(db_session))
    assert _get(client).status_code == 403
    client.cookies.clear()
    assert _get(client).status_code == 401


def test_viewing_changes_nothing_but_audits_view(client, db_session, admin):  # AC6
    _escrow(db_session, "HELD", 5)
    escrows_before = [(e.id, e.state, e.updated_at) for e in db_session.scalars(select(Escrow))]
    audit_before = db_session.scalar(select(func.count()).select_from(AuditLog))
    _get(client, transaction_type="GOODS")
    escrows_after = [(e.id, e.state, e.updated_at) for e in db_session.scalars(select(Escrow))]
    assert escrows_before == escrows_after
    new_rows = db_session.scalars(select(AuditLog).order_by(AuditLog.id.desc())
                                  .limit(db_session.scalar(select(func.count())
                                                           .select_from(AuditLog))
                                         - audit_before)).all()
    assert [r.event_type for r in new_rows] == ["ADMIN_VIEWED"]
    assert new_rows[0].details["filters"] == {"from": FROM, "to": TO,
                                              "transaction_type": "GOODS"}


def test_database_unavailable_is_503(client, db_session, admin, monkeypatch):
    from sqlalchemy.exc import OperationalError

    from app.modules.escrow import repository

    def boom(*a, **k):
        raise OperationalError("SELECT", {}, Exception("db down"))

    monkeypatch.setattr(repository, "state_totals", boom)
    r = _get(client)
    assert r.status_code == 503 and "by_state" not in r.text
