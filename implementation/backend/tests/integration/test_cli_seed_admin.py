"""T036 — seed-admin: ACTIVE Admin, all permissions, TOTP, no destination, refusal on repeat."""

import pytest
from sqlalchemy import select

from app.cli import CliError, seed_admin
from app.modules.audit.models import AuditLog
from app.modules.auth import mfa, repository
from app.modules.users import service as users
from app.modules.users.models import PERMISSIONS


def test_seed_admin_creates_active_admin(db_session):
    out = seed_admin(db_session, login="Admin@EPS.local", name="Admin One", password="Given-Pass-1")
    admin = users.get_by_login(db_session, "admin@eps.local")
    assert (admin.role, admin.status) == ("ADMIN", "ACTIVE")
    assert users.permissions(db_session, admin) == frozenset(PERMISSIONS)
    assert users.payout_destination(db_session, admin.id) is None
    method = repository.mfa_for_user(db_session, admin.id)
    assert method.status == "ACTIVE"
    assert mfa.decrypt_secret(method.secret_encrypted) == out["totp_secret"]
    assert out["password"] == "Given-Pass-1"
    assert "ADMIN_PROVISIONED" in db_session.scalars(select(AuditLog.event_type)).all()
    # secrets never stored in audit
    for row in db_session.scalars(select(AuditLog)):
        assert out["totp_secret"] not in str(row.details)


def test_seed_admin_generates_password_when_omitted(db_session):
    out = seed_admin(db_session, login="gen@eps.local", name="Gen")
    assert len(out["password"]) >= 20


def test_seed_admin_refuses_existing_login(db_session):
    seed_admin(db_session, login="dup@eps.local", name="A")
    with pytest.raises(CliError):
        seed_admin(db_session, login="DUP@eps.local", name="B")
