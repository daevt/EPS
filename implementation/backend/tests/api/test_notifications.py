"""T035 — notifications HTTP surface: own notifications only, idempotent mark-read."""

import uuid

from tests.factories import login, make_notification, make_user


def test_list_and_mark_read(client, db_session):
    user = make_user(db_session)
    other = make_user(db_session)
    mine = make_notification(db_session, recipient_id=user.id, message="for me")
    make_notification(db_session, recipient_id=other.id, message="not mine")
    csrf = login(client, user)

    r = client.get("/api/v1/notifications")
    assert r.status_code == 200
    assert [n["message"] for n in r.json()] == ["for me"]

    for _ in range(2):  # idempotent
        r = client.post(f"/api/v1/notifications/{mine.id}/read", headers={"X-CSRF-Token": csrf})
        assert r.status_code == 204
    assert client.get("/api/v1/notifications?unread_only=true").json() == []


def test_other_users_notification_is_not_found(client, db_session):
    user = make_user(db_session)
    theirs = make_notification(db_session)
    csrf = login(client, user)
    for nid in (theirs.id, uuid.uuid4()):
        r = client.post(f"/api/v1/notifications/{nid}/read", headers={"X-CSRF-Token": csrf})
        assert r.status_code == 404


def test_requires_authentication(client):
    assert client.get("/api/v1/notifications").status_code == 401
