"""T015 — lock_row serializes concurrent commands on the same row."""

import threading
import time
import uuid

import pytest
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.core.locking import lock_row
from app.modules.notifications.models import Notification
from tests.factories import make_notification


def test_lock_row_missing_row_raises_not_found(db_session):
    with pytest.raises(NotFound):
        lock_row(db_session, Notification, uuid.uuid4())


@pytest.mark.concurrency
def test_second_locker_waits_until_first_commits(committed_db):
    with Session(committed_db) as setup:
        note = make_notification(setup, message="lock-target")
        setup.commit()
        note_id = note.id

    events: list[tuple[str, float]] = []
    first_locked = threading.Event()

    def first() -> None:
        with Session(committed_db) as s:
            lock_row(s, Notification, note_id)
            events.append(("A-locked", time.monotonic()))
            first_locked.set()
            time.sleep(0.6)
            events.append(("A-commit", time.monotonic()))
            s.commit()

    def second() -> None:
        first_locked.wait(5)
        with Session(committed_db) as s:
            lock_row(s, Notification, note_id)
            events.append(("B-locked", time.monotonic()))
            s.commit()

    ta, tb = threading.Thread(target=first), threading.Thread(target=second)
    ta.start(), tb.start()
    ta.join(10), tb.join(10)

    order = [name for name, _ in sorted(events, key=lambda e: e[1])]
    assert order == ["A-locked", "A-commit", "B-locked"]
