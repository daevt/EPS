"""T125 — A4 View Audit Trail: A4-AC1…AC4, FR-072, FR-084."""

import pytest
from sqlalchemy import select

from app.modules.audit.models import AuditLog
from tests.factories import (
    current_code,
    force_state,
    login,
    make_admin,
    make_escrow,
    make_merchant_client,
    make_user,
)

URL = "/api/v1/admin/audit-events"


@pytest.fixture
def auditor(client, db_session):
    admin = make_admin(db_session, permissions=("AUDIT_VIEW",))
    login(client, admin)
    return admin


def _all(client, **params):
    items, cursor = [], None
    while True:
        r = client.get(URL, params={**params, **({"cursor": cursor} if cursor else {}),
                                    "limit": 200})
        assert r.status_code == 200, r.text
        items += r.json()["items"]
        cursor = r.json()["next_cursor"]
        if cursor is None:
            return items


def test_ordered_attributable_events_with_correlation(client, db_session, auditor):  # AC1
    buyer = make_user(db_session, login="buyer.one@demo.local")
    escrow = make_escrow(db_session, buyer=buyer)
    force_state(db_session, escrow, "HELD")
    items = _all(client, escrow_reference=escrow.reference)
    assert items and all(i["escrow_reference"] == escrow.reference for i in items)
    assert [i["id"] for i in items] == sorted(i["id"] for i in items)
    created = next(i for i in items if i["event_type"] == "ESCROW_CREATED")
    assert created["actor_display"] == "USER:b***@demo.local"
    assert created["correlation_id"]


def test_filters_and_pagination(client, db_session, auditor, frozen_clock):
    make_escrow(db_session)
    make_escrow(db_session)
    created = _all(client, event_type="ESCROW_CREATED")
    assert len(created) == 2 and {i["event_type"] for i in created} == {"ESCROW_CREATED"}
    first = client.get(URL, params={"limit": 1, "event_type": "ESCROW_CREATED"}).json()
    second = client.get(URL, params={"limit": 1, "event_type": "ESCROW_CREATED",
                                     "cursor": first["next_cursor"]}).json()
    assert first["items"][0]["id"] < second["items"][0]["id"]
    in_window = _all(client, **{"from": "2026-11-23T08:00:00Z", "to": "2026-11-23T10:00:00Z",
                                "event_type": "ESCROW_CREATED"})
    assert len(in_window) == 2
    assert _all(client, **{"from": "2026-11-24T00:00:00Z", "to": "2026-11-25T00:00:00Z",
                           "event_type": "ESCROW_CREATED"}) == []


def test_empty_result_for_unknown_reference(client, db_session, auditor):  # AC4
    r = client.get(URL, params={"escrow_reference": "ESC-DOESNOTEXIST"})
    assert r.status_code == 200 and r.json() == {"items": [], "next_cursor": None}


@pytest.mark.parametrize("params", [{"cursor": "abc"}, {"limit": 0}, {"limit": 500},
                                    {"from": "2026-11-24T00:00:00Z",
                                     "to": "2026-11-23T00:00:00Z"}])
def test_invalid_query(client, db_session, auditor, params):
    assert client.get(URL, params=params).status_code == 422


def test_no_secrets_and_personal_data_masked(client, db_session, frozen_clock):  # AC2
    user = make_user(db_session, login="secret.holder@demo.local")
    csrf_user = login(client, user)
    session_cookie = client.cookies["eps_session"]
    code = current_code(user.totp_secret)
    # a failed password attempt and a failed MFA attempt are audited too
    client.post("/api/v1/auth/login", json={"login_identifier": user.login,
                                            "password": "Wrong-Password-77"})
    merchant, client_secret = make_merchant_client(db_session, seller=user.user)
    client.get("/api/v1/merchant/escrows/x", auth=(merchant.client_id, client_secret))
    frozen_clock.advance(seconds=30)
    login(client, make_admin(db_session, permissions=("AUDIT_VIEW",)))
    response_text = client.get(URL, params={"limit": 200}).text
    items = _all(client)
    assert items
    for secret in (user.password, "Wrong-Password-77", user.totp_secret, code,
                   session_cookie, csrf_user, client_secret, "secret.holder@demo.local"):
        assert secret not in response_text, secret
    assert "s***@demo.local" in response_text


def test_audit_trail_is_read_only(client, db_session, auditor):  # AC3
    event_id = db_session.scalars(select(AuditLog.id)).first()
    csrf = client.cookies["eps_csrf"]
    headers = {"X-CSRF-Token": csrf}
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        r = client.request(method, URL, headers=headers, json={})
        assert r.status_code == 405 and r.json()["code"] == "METHOD_NOT_ALLOWED", method
        r = client.request(method, f"{URL}/{event_id}", headers=headers, json={})
        assert r.status_code == 405, method
    assert client.get(f"{URL}/{event_id}").status_code == 405


def test_permission_required(client, db_session, frozen_clock):  # AC4
    login(client, make_admin(db_session, permissions=("ANALYTICS_VIEW",)))
    assert client.get(URL).status_code == 403
    frozen_clock.advance(seconds=30)
    login(client, make_user(db_session))
    assert client.get(URL).status_code == 403
    client.cookies.clear()
    assert client.get(URL).status_code == 401


def test_each_query_appends_admin_viewed(client, db_session, auditor):
    client.get(URL, params={"event_type": "ESCROW_CREATED"})
    client.get(URL, params={"escrow_reference": "ESC-X"})
    viewed = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "ADMIN_VIEWED").order_by(AuditLog.id)).all()
    assert [v.details["filters"] for v in viewed] == [{"event_type": "ESCROW_CREATED"},
                                                      {"escrow_reference": "ESC-X"}]
    assert all(v.details["permission"] == "AUDIT_VIEW" for v in viewed)


def test_database_unavailable_is_503(client, db_session, auditor, monkeypatch):
    from sqlalchemy.exc import OperationalError

    from app.modules.audit import repository

    def boom(*a, **k):
        raise OperationalError("SELECT", {}, Exception("db down"))

    monkeypatch.setattr(repository, "page", boom)
    r = client.get(URL)
    assert r.status_code == 503 and "items" not in r.text
