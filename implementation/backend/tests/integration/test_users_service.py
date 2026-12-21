"""T028 — account lifecycle and payout destination generation (FR-007)."""

import re

import pytest

from app.modules.users import service as users
from tests.factories import make_admin, make_user


def test_create_pending_user_is_ordinary_and_inactive(db_session):
    u = users.create_pending_user(db_session, login_identifier="  New@Example.TEST ",
                                  display_name=" New ", password_hash="h")
    assert (u.role, u.status, u.login_identifier, u.display_name) == (
        "USER", "PENDING_MFA_ENROLLMENT", "new@example.test", "New")
    assert users.payout_destination(db_session, u.id) is None


def test_activate_generates_destination_once(db_session, frozen_clock):
    u = users.create_pending_user(db_session, login_identifier="act@example.test",
                                  display_name="A", password_hash="h")
    dest = users.activate(db_session, u)
    assert u.status == "ACTIVE" and u.activated_at == frozen_clock.current
    assert re.fullmatch(r"SIM-BANK-\d{12}", dest.account_ref)
    again = users.activate(db_session, u)
    assert again.id == dest.id and again.account_ref == dest.account_ref


def test_admins_get_no_destination(db_session):
    admin = make_admin(db_session)
    assert users.activate(db_session, admin.user) is None
    assert users.payout_destination(db_session, admin.id) is None


def test_get_by_login_is_case_insensitive(db_session):
    u = make_user(db_session, login="case@example.test")
    assert users.get_by_login(db_session, "CASE@Example.Test").id == u.id


def test_permissions(db_session):
    admin = make_admin(db_session, permissions=("AUDIT_VIEW",))
    assert users.has_permission(db_session, admin.user, "AUDIT_VIEW")
    assert not users.has_permission(db_session, admin.user, "RECONCILE")
    ordinary = make_user(db_session)
    assert users.permissions(db_session, ordinary.user) == frozenset()
    with pytest.raises(ValueError):
        users.grant_permissions(db_session, ordinary.user, ["AUDIT_VIEW"])
    with pytest.raises(ValueError):
        users.grant_permissions(db_session, admin.user, ["GOD_MODE"])
