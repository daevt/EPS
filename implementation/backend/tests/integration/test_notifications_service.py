"""T018 — notification service and immutability trigger."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.errors import NotFound
from app.modules.notifications import service
from tests.factories import make_notification, make_user


def test_create_and_list_unread(db_session, frozen_clock):
    user = make_user(db_session).id
    make_notification(db_session, recipient_id=user, message="one")
    frozen_clock.advance(minutes=1)
    make_notification(db_session, recipient_id=user, message="two")
    make_notification(db_session, message="someone else")
    notes = service.list_for(db_session, user)
    assert [n.message for n in notes] == ["two", "one"]


def test_unknown_type_rejected(db_session):
    with pytest.raises(ValueError):
        service.create(db_session, recipient_id=uuid.uuid4(), type="SPAM", message="x")


def test_mark_read_is_idempotent(db_session, frozen_clock):
    user = make_user(db_session).id
    note = make_notification(db_session, recipient_id=user)
    service.mark_read(db_session, user, note.id)
    first = note.read_at
    frozen_clock.advance(minutes=5)
    service.mark_read(db_session, user, note.id)
    assert note.read_at == first
    assert service.list_for(db_session, user, unread_only=True) == []


def test_other_users_notification_is_not_found(db_session):
    note = make_notification(db_session)
    with pytest.raises(NotFound):
        service.mark_read(db_session, uuid.uuid4(), note.id)


@pytest.mark.parametrize("statement", [
    "UPDATE notifications SET message = 'edited'",
    "DELETE FROM notifications",
])
def test_only_read_at_is_updatable(db_session, statement):
    make_notification(db_session)
    with pytest.raises(DBAPIError), db_session.begin_nested():
        db_session.execute(text(statement))
