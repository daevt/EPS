"""T010 — transaction helper commits or rolls back atomically."""

import pytest
from sqlalchemy import func, select

from app.db import transaction
from app.models_base import NAMING_CONVENTION
from app.modules.notifications.models import Notification
from tests.factories import make_notification


def _count(session, message: str) -> int:
    return session.scalar(
        select(func.count()).select_from(Notification).where(Notification.message == message)
    )


def test_transaction_commits_on_success(db_session):
    with transaction(db_session):
        make_notification(db_session, message="committed")
    assert _count(db_session, "committed") == 1


def test_transaction_rolls_back_on_error(db_session):
    with pytest.raises(RuntimeError), transaction(db_session):
        make_notification(db_session, message="rolled-back")
        raise RuntimeError("fail mid-command")
    assert _count(db_session, "rolled-back") == 0


def test_naming_convention_covers_all_constraint_kinds():
    assert set(NAMING_CONVENTION) == {"ix", "uq", "ck", "fk", "pk"}


def test_engine_uses_read_committed(engine):
    with engine.connect() as conn:
        level = conn.exec_driver_sql("SHOW transaction_isolation").scalar_one()
    assert level == "read committed"
