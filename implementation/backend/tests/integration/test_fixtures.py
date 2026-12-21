"""Self-checks for the test infrastructure (T019)."""

from sqlalchemy import func, select, text

from app.modules.notifications.models import Notification
from tests.factories import make_notification


def test_tests_use_eps_test_database(engine):
    assert engine.url.database == "eps_test"


def test_db_session_changes_do_not_leak_between_tests_part1(db_session):
    make_notification(db_session, message="leak-check")
    db_session.commit()  # releases the savepoint only
    count = db_session.scalar(
        select(func.count()).select_from(Notification).where(Notification.message == "leak-check")
    )
    assert count == 1


def test_db_session_changes_do_not_leak_between_tests_part2(db_session):
    count = db_session.scalar(
        select(func.count()).select_from(Notification).where(Notification.message == "leak-check")
    )
    assert count == 0


def test_schema_is_at_head(db_session):
    from alembic.script import ScriptDirectory

    from tests.conftest import alembic_config

    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    version = db_session.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert version == head


def test_frozen_clock_advances(frozen_clock):
    from app.core import clock

    start = clock.now()
    frozen_clock.advance(minutes=15)
    assert (clock.now() - start).total_seconds() == 900
