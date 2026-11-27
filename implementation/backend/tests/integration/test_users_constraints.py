"""T024 — identity table constraints."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.modules.users.models import AdminPermission, PayoutDestination, User
from tests.factories import make_admin, make_user


def _user(**kw) -> User:
    base = dict(login_identifier="x@example.test", display_name="X", password_hash="h",
                role="USER", status="ACTIVE")
    base.update(kw)
    return User(**base)


def _expect_integrity(db_session, obj):
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(obj)
        db_session.flush()


def test_login_identifier_unique_case_insensitive(db_session):
    make_user(db_session, login="Alice@Example.test")
    _expect_integrity(db_session, _user(login_identifier="alice@example.TEST"))


@pytest.mark.parametrize("field,value", [("role", "ROOT"), ("status", "BANNED"),
                                         ("failed_login_count", -1)])
def test_check_constraints(db_session, field, value):
    _expect_integrity(db_session, _user(login_identifier=f"{field}@example.test",
                                        **{field: value}))


def test_permission_values_are_restricted(db_session):
    admin = make_admin(db_session, permissions=())
    _expect_integrity(db_session, AdminPermission(user_id=admin.id, permission="GOD_MODE"))


def test_payout_destination_format_and_uniqueness(db_session):
    a = make_user(db_session)
    dest = db_session.query(PayoutDestination).filter_by(user_id=a.id).one()
    assert dest.account_ref.startswith("SIM-BANK-") and len(dest.account_ref) == 21
    b = make_user(db_session)
    _expect_integrity(db_session, PayoutDestination(user_id=b.id, account_ref=dest.account_ref))
    _expect_integrity(db_session, PayoutDestination(user_id=a.id, account_ref="SIM-BANK-1"))


@pytest.mark.parametrize("statement", [
    "UPDATE payout_destinations SET account_ref = 'SIM-BANK-000000000000'",
    "DELETE FROM payout_destinations",
])
def test_payout_destination_is_immutable(db_session, statement):
    make_user(db_session)
    with pytest.raises(DBAPIError, match="immutable"), db_session.begin_nested():
        db_session.execute(text(statement))


def test_user_delete_is_restricted_by_foreign_keys(db_session):
    u = make_user(db_session)
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.execute(text("DELETE FROM users WHERE id = :id"), {"id": u.id})
