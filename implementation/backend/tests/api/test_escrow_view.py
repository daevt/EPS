"""T060 — U4 View/Track Escrows: U4-AC1, AC3, AC4, AC5, AC6 (AC2 in T078)."""

import uuid

from sqlalchemy.exc import OperationalError

from app.modules.escrow import repository
from tests.factories import force_state, login, make_escrow, make_user


def test_list_shows_only_my_escrows_with_role_and_state_filters(client, db_session):
    me, other, stranger = make_user(db_session), make_user(db_session), make_user(db_session)
    buying = make_escrow(db_session, buyer=me, seller=other)
    selling = make_escrow(db_session, buyer=other, seller=me, state="AWAITING_FUNDING")
    make_escrow(db_session, buyer=other, seller=stranger)  # not mine
    login(client, me)

    items = client.get("/api/v1/escrows").json()["items"]
    assert {i["id"] for i in items} == {str(buying.id), str(selling.id)}
    roles = {i["id"]: i["my_role"] for i in items}
    assert roles[str(buying.id)] == "BUYER" and roles[str(selling.id)] == "SELLER"

    assert [i["id"] for i in client.get("/api/v1/escrows?role=SELLER").json()["items"]] == [
        str(selling.id)]
    assert [i["id"] for i in client.get(
        "/api/v1/escrows?state=AWAITING_SELLER").json()["items"]] == [str(buying.id)]


def test_detail_shows_terms_snapshot_and_state(client, db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    login(client, seller)
    body = client.get(f"/api/v1/escrows/{escrow.id}").json()
    assert body["deliverable_description"] and body["acceptance_criteria"]
    assert body["buyer"]["id"] == str(buyer.id) and body["my_role"] == "SELLER"
    assert body["allowed_actions"] == ["ACCEPT_TERMS", "REJECT_TERMS"]
    assert body["payment_status"] == {"current_attempt": None, "is_pending": False}
    assert body["simulated"] is True


def test_other_users_escrow_is_not_disclosed(client, db_session):
    escrow = make_escrow(db_session)
    login(client, make_user(db_session))
    r1 = client.get(f"/api/v1/escrows/{escrow.id}")
    r2 = client.get(f"/api/v1/escrows/{uuid.uuid4()}")
    assert r1.status_code == r2.status_code == 404
    assert r1.json()["detail"] == r2.json()["detail"]


def test_empty_list(client, db_session):
    login(client, make_user(db_session))
    assert client.get("/api/v1/escrows").json() == {"items": [], "next_cursor": None}


def test_read_failure_returns_503_without_data(client, db_session, monkeypatch):
    user = make_user(db_session)
    escrow = make_escrow(db_session, buyer=user)
    login(client, user)

    def boom(*a, **kw):
        raise OperationalError("SELECT", {}, Exception("connection lost"))

    monkeypatch.setattr(repository, "get", boom)
    monkeypatch.setattr(repository, "list_page", boom)
    for url in (f"/api/v1/escrows/{escrow.id}", "/api/v1/escrows"):
        r = client.get(url)
        assert r.status_code == 503
        assert r.json()["code"] == "TEMPORARILY_UNAVAILABLE"
        assert "state" not in r.json()


def test_viewing_does_not_change_the_escrow(client, db_session):
    user = make_user(db_session)
    escrow = make_escrow(db_session, buyer=user)
    force_state(db_session, escrow, "HELD")
    before = (escrow.updated_at, escrow.state_version, escrow.state)
    login(client, user)
    for _ in range(3):
        client.get(f"/api/v1/escrows/{escrow.id}")
        client.get("/api/v1/escrows")
    db_session.refresh(escrow)
    assert (escrow.updated_at, escrow.state_version, escrow.state) == before


def test_pagination_via_api(client, db_session, frozen_clock):
    user = make_user(db_session)
    for _ in range(3):
        make_escrow(db_session, buyer=user)
        frozen_clock.advance(seconds=1)
    login(client, user)
    page1 = client.get("/api/v1/escrows?limit=2").json()
    page2 = client.get(f"/api/v1/escrows?limit=2&cursor={page1['next_cursor']}").json()
    assert len(page1["items"]) == 2 and len(page2["items"]) == 1
    assert page2["next_cursor"] is None
    assert client.get("/api/v1/escrows?limit=0").status_code == 422


def test_list_items_carry_allowed_actions(client, db_session):
    """The overview shows escrows needing the user's action from the same predicates."""
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    login(client, seller)
    (item,) = client.get("/api/v1/escrows").json()["items"]
    assert item["allowed_actions"] == ["ACCEPT_TERMS", "REJECT_TERMS"]
    detail = client.get(f"/api/v1/escrows/{escrow.id}").json()
    assert detail["allowed_actions"] == item["allowed_actions"]
