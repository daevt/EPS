"""T017 — idempotency record/replay/conflict semantics (research.md R6, FR-028)."""

import threading
import uuid

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import errors
from app.core.idempotency import (
    IdempotencyContext,
    request_hash,
    require_idempotency_key,
    run_idempotent,
)
from app.core.idempotency_models import IdempotencyRecord
from app.modules.notifications.models import Notification
from tests.factories import make_notification

ACTOR = uuid.uuid4()


def _ctx(key: str, payload: dict, actor: uuid.UUID = ACTOR) -> IdempotencyContext:
    return IdempotencyContext.build("USER", actor, "test.create", key, payload)


def _create(session: Session, message: str):
    def op():
        note = make_notification(session, message=message)
        return 201, {"id": str(note.id), "message": message}, note.id
    return op


def _notes(session: Session, message: str) -> int:
    return session.scalar(
        select(func.count()).select_from(Notification).where(Notification.message == message)
    )


def test_request_hash_is_order_independent():
    assert request_hash({"a": 1, "b": 2}) == request_hash({"b": 2, "a": 1})
    assert request_hash({"a": 1}) != request_hash({"a": 2})


def test_first_call_runs_and_repeat_replays(db_session):
    first = run_idempotent(db_session, _ctx("key-0001", {"m": "x"}), _create(db_session, "x"))
    again = run_idempotent(db_session, _ctx("key-0001", {"m": "x"}), _create(db_session, "x"))
    assert (first.status, first.replayed) == (201, False)
    assert (again.status, again.replayed) == (201, True)
    assert again.body == first.body
    assert _notes(db_session, "x") == 1


def test_same_key_different_request_conflicts(db_session):
    run_idempotent(db_session, _ctx("key-0002", {"m": "a"}), _create(db_session, "a"))
    with pytest.raises(errors.Conflict) as exc:
        run_idempotent(db_session, _ctx("key-0002", {"m": "b"}), _create(db_session, "b"))
    assert exc.value.code == "IDEMPOTENCY_KEY_REUSED"
    assert _notes(db_session, "b") == 0


def test_keys_are_scoped_per_actor(db_session):
    run_idempotent(db_session, _ctx("key-0003", {"m": "p"}), _create(db_session, "p"))
    other = run_idempotent(db_session, _ctx("key-0003", {"m": "p"}, actor=uuid.uuid4()),
                           _create(db_session, "p"))
    assert other.replayed is False
    assert _notes(db_session, "p") == 2


def test_failed_operation_rolls_back_record_so_key_can_be_retried(db_session):
    def failing():
        make_notification(db_session, message="fail")
        raise errors.ValidationFailed("bad input")

    with pytest.raises(errors.ValidationFailed):
        run_idempotent(db_session, _ctx("key-0004", {"m": "f"}), failing)
    assert db_session.scalar(select(func.count()).select_from(IdempotencyRecord)) == 0
    ok = run_idempotent(db_session, _ctx("key-0004", {"m": "f"}), _create(db_session, "f"))
    assert ok.replayed is False and _notes(db_session, "fail") == 0


def test_header_dependency_validates_presence_and_length():
    app = FastAPI()
    errors.install_error_handlers(app)

    @app.post("/x")
    def x(key: str = Depends(require_idempotency_key)):
        return {"key": key}

    c = TestClient(app)
    assert c.post("/x").json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    assert c.post("/x", headers={"Idempotency-Key": "short"}).json()["code"] == \
        "IDEMPOTENCY_KEY_INVALID"
    assert c.post("/x", headers={"Idempotency-Key": "a" * 129}).status_code == 422
    assert c.post("/x", headers={"Idempotency-Key": "valid-key-1"}).json() == {"key": "valid-key-1"}


def test_replayed_response_sets_header(db_session):
    run_idempotent(db_session, _ctx("key-0005", {"m": "h"}), _create(db_session, "h"))
    replay = run_idempotent(db_session, _ctx("key-0005", {"m": "h"}), _create(db_session, "h"))
    resp = replay.to_response()
    assert resp.status_code == 201 and resp.headers["Idempotent-Replayed"] == "true"


@pytest.mark.concurrency
def test_concurrent_duplicates_execute_once(committed_db):
    barrier = threading.Barrier(5)
    results = []

    def worker():
        with Session(committed_db) as s:
            barrier.wait()
            results.append(run_idempotent(s, _ctx("key-race", {"m": "race"}), _create(s, "race")))

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)

    assert len(results) == 5
    assert sum(1 for r in results if not r.replayed) == 1
    assert len({r.body["id"] for r in results}) == 1
    with Session(committed_db) as s:
        assert _notes(s, "race") == 1
