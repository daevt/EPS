"""T131 — B1.API-AC1…AC6 and U4.API-AC1…AC5 (FR-060–FR-062, UQ-10)."""

import pytest
from sqlalchemy import func, select

from app.modules.audit.models import AuditLog
from app.modules.escrow.models import Escrow
from app.modules.payments.models import PaymentAttempt
from tests.factories import (
    force_state,
    login,
    make_escrow,
    make_merchant_client,
    make_user,
    start_funding,
)

URL = "/api/v1/merchant/escrows"
STATUS_KEYS = {"reference", "state", "transaction_type", "amount_vnd",
               "pending_query_reference", "created_at", "updated_at", "simulated"}


@pytest.fixture
def shop(db_session):
    seller = make_user(db_session, login="shop.seller@demo.local")
    buyer = make_user(db_session, login="shop.buyer@demo.local")
    client_row, secret = make_merchant_client(db_session, seller=seller.user)
    # Commit into the test's outer transaction: a failed request rolls back only its own
    # savepoint, not the fixture (the outer transaction is still rolled back at teardown).
    db_session.commit()
    return seller, buyer, (client_row.client_id, secret), client_row


def _body(buyer, **extra):
    return {"buyer_login_identifier": buyer.login, "transaction_type": "GOODS",
            "amount_vnd": 2_500_000, "deliverable_description": "1 handmade lamp",
            "acceptance_criteria": "Works and matches photos", **extra}


def _create(client, auth, body, key="merchant-0001"):
    return client.post(URL, json=body, auth=auth, headers={"Idempotency-Key": key})


# ----------------------------------------------------------------------------- B1.API

def test_create_for_bound_seller(client, db_session, shop):  # B1.API-AC1
    seller, buyer, auth, client_row = shop
    r = _create(client, auth, _body(buyer))
    assert r.status_code == 201, r.text
    body = r.json()
    assert set(body) == STATUS_KEYS
    assert (body["state"], body["amount_vnd"], body["pending_query_reference"]) == (
        "AWAITING_SELLER", 2_500_000, None)
    escrow = db_session.scalars(select(Escrow).where(Escrow.reference == body["reference"])
                                ).one()
    assert (escrow.created_via, escrow.merchant_client_id) == ("MERCHANT", client_row.id)
    assert (escrow.buyer_id, escrow.seller_id) == (buyer.id, seller.id)
    created = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "ESCROW_CREATED", AuditLog.escrow_id == escrow.id)).one()
    assert created.actor_type == "MERCHANT"


def test_explicit_matching_seller_is_accepted(client, db_session, shop):
    seller, buyer, auth, _ = shop
    r = _create(client, auth, _body(buyer, seller_login_identifier=seller.login))
    assert r.status_code == 201


@pytest.mark.parametrize("auth", [None, ("mc_unknown", "x"), "wrong-secret"])
def test_invalid_credentials(client, db_session, shop, auth):  # B1.API-AC2
    _, buyer, good, _ = shop
    if auth == "wrong-secret":
        auth = (good[0], "not-the-secret")
    r = client.post(URL, json=_body(buyer), auth=auth, headers={"Idempotency-Key": "k-000001"})
    assert r.status_code == 401 and r.json()["code"] == "MERCHANT_UNAUTHENTICATED"
    assert "reference" not in r.text
    assert db_session.scalar(select(func.count()).select_from(Escrow)) == 0


def test_human_session_not_accepted(client, db_session, shop):
    _, buyer, _, _ = shop
    login(client, buyer)
    assert client.get(URL).status_code == 401


def test_wrong_seller_rejected(client, db_session, shop):  # B1.API-AC3
    _, buyer, auth, _ = shop
    other = make_user(db_session)
    for seller_login in (other.login, "ghost@demo.local"):
        r = _create(client, auth, _body(buyer, seller_login_identifier=seller_login),
                    key=f"merchant-{seller_login[:6]}")
        assert r.status_code == 403 and r.json()["code"] == "SELLER_NOT_BOUND"
    assert db_session.scalar(select(func.count()).select_from(Escrow)) == 0


def test_same_b1_rules_apply(client, db_session, shop):
    seller, buyer, auth, _ = shop
    r = _create(client, auth, _body(buyer, buyer_login_identifier="ghost@demo.local"))
    assert r.status_code == 422 and r.json()["code"] == "UNKNOWN_BUYER"
    r = _create(client, auth, _body(seller), key="merchant-0002")  # Buyer == bound Seller
    assert r.status_code == 422 and r.json()["code"] == "SELF_TRADE"
    for bad in ({"amount_vnd": 0}, {"amount_vnd": 1.5}, {"amount_vnd": "1000"},
                {"transaction_type": "RENTAL"}, {"deliverable_description": ""}):
        assert _create(client, auth, _body(buyer, **bad), key="merchant-0003"
                       ).status_code == 422


def test_duplicate_and_conflicting_reference(client, db_session, shop):  # B1.API-AC4
    _, buyer, auth, _ = shop
    first = _create(client, auth, _body(buyer))
    again = _create(client, auth, _body(buyer))
    assert again.status_code == 201 and again.json() == first.json()
    assert again.headers.get("Idempotent-Replayed") == "true"
    changed = _create(client, auth, _body(buyer, amount_vnd=999))
    assert changed.status_code == 409 and changed.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert db_session.scalar(select(func.count()).select_from(Escrow)) == 1


def test_keys_are_scoped_per_client(client, db_session, shop):
    seller, buyer, auth, _ = shop
    other_row, other_secret = make_merchant_client(db_session, seller=seller.user)
    a = _create(client, auth, _body(buyer))
    b = _create(client, (other_row.client_id, other_secret), _body(buyer))
    assert a.status_code == b.status_code == 201
    assert a.json()["reference"] != b.json()["reference"]


@pytest.mark.parametrize("flag", [{"state": "HELD"}, {"seller_accepted": True},
                                  {"funded": True}, {"created_via": "USER"},
                                  {"merchant_client_id": "x"}, {"release": True},
                                  {"is_admin": True}, {"amount_vnd_override": 1}])
def test_privileged_flags_rejected(client, db_session, shop, flag):  # B1.API-AC5, AC6
    _, buyer, auth, _ = shop
    assert _create(client, auth, _body(buyer, **flag)).status_code == 422
    assert db_session.scalar(select(func.count()).select_from(Escrow)) == 0


def test_no_merchant_participant_actions_exist(app_instance):  # B1.API-AC5
    merchant_routes = sorted((sorted(r.methods), r.path) for r in app_instance.routes
                             if getattr(r, "path", "").startswith("/api/v1/merchant"))
    assert merchant_routes == [(["GET"], "/api/v1/merchant/escrows"),
                               (["GET"], "/api/v1/merchant/escrows/{reference}"),
                               (["POST"], "/api/v1/merchant/escrows")]


def test_real_parties_act_on_merchant_escrow(client, db_session, shop, frozen_clock):
    seller, buyer, auth, _ = shop
    ref = _create(client, auth, _body(buyer)).json()["reference"]
    escrow = db_session.scalars(select(Escrow).where(Escrow.reference == ref)).one()
    csrf = login(client, seller)
    r = client.post(f"/api/v1/escrows/{escrow.id}/seller-response",
                    json={"decision": "ACCEPT"},
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "s1-000001"})
    assert r.status_code == 200, r.text
    frozen_clock.advance(seconds=30)
    csrf = login(client, buyer)
    r = client.post(f"/api/v1/escrows/{escrow.id}/cancel", json={"reason": "changed mind"},
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "b2-000001"})
    assert r.status_code == 200 and r.json()["state"] == "CANCELLED"
    client.cookies.clear()
    assert client.get(f"{URL}/{ref}", auth=auth).json()["state"] == "CANCELLED"


# ----------------------------------------------------------------------------- U4.API

def test_view_own_with_pending_query_reference(client, db_session, shop):  # U4.API-AC1
    _, buyer, auth, _ = shop
    ref = _create(client, auth, _body(buyer)).json()["reference"]
    escrow = db_session.scalars(select(Escrow).where(Escrow.reference == ref)).one()
    force_state(db_session, escrow, "AWAITING_FUNDING")
    attempt = start_funding(db_session, escrow, buyer)
    body = client.get(f"{URL}/{ref}", auth=auth).json()
    assert set(body) == STATUS_KEYS
    assert (body["state"], body["pending_query_reference"]) == ("FUNDING_PENDING",
                                                                attempt.reference)


def test_cross_client_and_unknown_are_404(client, db_session, shop):  # U4.API-AC2
    seller, buyer, auth, _ = shop
    ref = _create(client, auth, _body(buyer)).json()["reference"]
    other_row, other_secret = make_merchant_client(db_session, seller=seller.user)
    other = (other_row.client_id, other_secret)
    r = client.get(f"{URL}/{ref}", auth=other)
    assert r.status_code == 404 and ref not in r.text
    assert client.get(f"{URL}/ESC-UNKNOWN", auth=auth).status_code == 404
    assert client.get(URL, auth=other).json() == []
    denied = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "ACCESS_DENIED")).one()
    assert denied.actor_type == "MERCHANT"


def test_human_created_escrow_with_same_seller_invisible(client, db_session, shop):  # FR-060
    seller, buyer, auth, _ = shop
    human = make_escrow(db_session, buyer=buyer, seller=seller)
    assert client.get(f"{URL}/{human.reference}", auth=auth).status_code == 404
    assert client.get(URL, auth=auth).json() == []


def test_list_own_paginates_newest_first(client, db_session, shop, frozen_clock):
    _, buyer, auth, _ = shop
    refs = []
    for i in range(3):
        refs.append(_create(client, auth, _body(buyer), key=f"merchant-000{i}").json()[
            "reference"])
        frozen_clock.advance(seconds=1)
    page1 = client.get(URL, params={"limit": 2}, auth=auth)
    assert [e["reference"] for e in page1.json()] == refs[::-1][:2]
    cursor = page1.headers["X-Next-Cursor"]
    page2 = client.get(URL, params={"limit": 2, "cursor": cursor}, auth=auth)
    assert [e["reference"] for e in page2.json()] == [refs[0]]
    assert "X-Next-Cursor" not in page2.headers
    assert client.get(URL, params={"cursor": "%%%"}, auth=auth).status_code == 422


def test_data_minimization(client, db_session, shop):  # U4.API-AC3
    seller, buyer, auth, _ = shop
    ref = _create(client, auth, _body(buyer)).json()["reference"]
    text = client.get(f"{URL}/{ref}", auth=auth).text + client.get(URL, auth=auth).text
    for leaked in (buyer.login, seller.login, "1 handmade lamp", "Works and matches",
                   "evidence", "dispute", "audit", "buyer", "seller", "allowed_actions"):
        assert leaked not in text, leaked


def test_polling_is_read_only(client, db_session, shop):  # U4.API-AC4
    _, buyer, auth, _ = shop
    ref = _create(client, auth, _body(buyer)).json()["reference"]
    escrow = db_session.scalars(select(Escrow).where(Escrow.reference == ref)).one()
    force_state(db_session, escrow, "AWAITING_FUNDING")
    before = (escrow.state, escrow.state_version, escrow.updated_at)
    audit_before = db_session.scalar(select(func.count()).select_from(AuditLog))
    for _ in range(5):
        client.get(f"{URL}/{ref}", auth=auth)
        client.get(URL, auth=auth)
    db_session.refresh(escrow)
    assert (escrow.state, escrow.state_version, escrow.updated_at) == before
    assert db_session.scalar(select(func.count()).select_from(PaymentAttempt)) == 0
    assert db_session.scalar(select(func.count()).select_from(AuditLog)) == audit_before


def test_read_failure_is_503_without_status(client, db_session, shop, monkeypatch):  # AC5
    from sqlalchemy.exc import OperationalError

    from app.modules.escrow import repository

    _, buyer, auth, _ = shop
    ref = _create(client, auth, _body(buyer)).json()["reference"]

    def boom(*a, **k):
        raise OperationalError("SELECT", {}, Exception("db down"))

    monkeypatch.setattr(repository, "get_by_reference", boom)
    monkeypatch.setattr(repository, "list_page", boom)
    for r in (client.get(f"{URL}/{ref}", auth=auth), client.get(URL, auth=auth)):
        assert r.status_code == 503 and r.json()["code"] == "TEMPORARILY_UNAVAILABLE"
        assert "state" not in r.json() and "AWAITING" not in r.text


def test_status_lookup_failure_is_503(client, db_session, shop, monkeypatch):  # AC5
    from sqlalchemy.exc import OperationalError

    from app.modules.payments import service as payments

    _, buyer, auth, _ = shop
    ref = _create(client, auth, _body(buyer)).json()["reference"]

    def boom(*a, **k):
        raise OperationalError("SELECT", {}, Exception("db down"))

    monkeypatch.setattr(payments, "summary_for_escrow", boom)
    for r in (client.get(f"{URL}/{ref}", auth=auth), client.get(URL, auth=auth)):
        assert r.status_code == 503 and "AWAITING" not in r.text
