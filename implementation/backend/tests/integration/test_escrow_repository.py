"""T050 — references, keyset pagination, lock."""

import re
import threading
import time

import pytest
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.modules.escrow import repository
from tests.factories import make_escrow, make_user


def test_reference_format(db_session):
    escrow = make_escrow(db_session)
    assert re.fullmatch(r"ESC-\d{8}-[A-Z0-9]{6}", escrow.reference)
    assert repository.get_by_reference(db_session, escrow.reference).id == escrow.id


def test_keyset_pagination_is_stable_and_complete(db_session, frozen_clock):
    buyer = make_user(db_session)
    created = []
    for _ in range(7):
        created.append(make_escrow(db_session, buyer=buyer).id)
        frozen_clock.advance(seconds=1)
    seen, cursor = [], None
    while True:
        rows, cursor = repository.list_page(db_session, party_user_id=buyer.id, cursor=cursor,
                                            limit=3)
        seen.extend(r.id for r in rows)
        if cursor is None:
            break
    assert seen == list(reversed(created))


def test_role_and_state_filters(db_session):
    a, b = make_user(db_session), make_user(db_session)
    as_buyer = make_escrow(db_session, buyer=a, seller=b)
    as_seller = make_escrow(db_session, buyer=b, seller=a, state="AWAITING_FUNDING")
    ids = lambda **kw: [e.id for e in repository.list_page(db_session, party_user_id=a.id,  # noqa: E731
                                                            **kw)[0]]
    assert set(ids()) == {as_buyer.id, as_seller.id}
    assert ids(role="BUYER") == [as_buyer.id]
    assert ids(role="SELLER") == [as_seller.id]
    assert ids(state="AWAITING_FUNDING") == [as_seller.id]


def test_invalid_cursor(db_session):
    with pytest.raises(ValidationFailed):
        repository.list_page(db_session, cursor="not-a-cursor")


def test_get_for_update_missing(db_session):
    import uuid

    with pytest.raises(NotFound):
        repository.get_for_update(db_session, uuid.uuid4())


@pytest.mark.concurrency
def test_get_for_update_serializes(committed_db):
    with Session(committed_db) as s:
        escrow = make_escrow(s)
        s.commit()
        eid = escrow.id
    order: list[str] = []
    locked = threading.Event()

    def first():
        with Session(committed_db) as s:
            repository.get_for_update(s, eid)
            order.append("A")
            locked.set()
            time.sleep(0.5)
            s.commit()

    def second():
        locked.wait(5)
        with Session(committed_db) as s:
            repository.get_for_update(s, eid)
            order.append("B")
            s.commit()

    t1, t2 = threading.Thread(target=first), threading.Thread(target=second)
    t1.start(), t2.start()
    t1.join(10), t2.join(10)
    assert order == ["A", "B"]
