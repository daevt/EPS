"""T036 — reset-mfa (FR-002, analysis L3): old codes and sessions stop working."""

import pytest
from sqlalchemy import select

from app.cli import CliError, reset_mfa, seed_admin
from app.modules.audit.models import AuditLog
from app.modules.auth import mfa
from tests.factories import current_code, login, make_user


def test_reset_ordinary_user_requires_reenrollment(client, db_session, frozen_clock):
    user = make_user(db_session)
    login(client, user)
    out = reset_mfa(db_session, login=user.login)
    assert out["sessions_revoked"] == 1
    assert client.get("/api/v1/auth/me").status_code == 401  # session revoked
    db_session.refresh(user.user)
    assert user.user.status == "PENDING_MFA_ENROLLMENT"
    frozen_clock.advance(seconds=30)
    r = client.post("/api/v1/auth/login",
                    json={"login_identifier": user.login, "password": user.password})
    assert r.status_code == 401  # inactive until re-enrolled

    secret = out["otpauth_uri"].split("secret=")[1].split("&")[0]
    r = client.post("/api/v1/auth/register/verify-mfa",
                    json={"enrollment_token": out["enrollment_token"],
                          "code": mfa.code_for_step(secret, mfa.current_step())})
    assert r.status_code == 200
    frozen_clock.advance(seconds=30)
    challenge = client.post("/api/v1/auth/login", json={
        "login_identifier": user.login, "password": user.password}).json()["challenge_token"]
    old = client.post("/api/v1/auth/login/mfa",
                      json={"challenge_token": challenge, "code": current_code(user.totp_secret)})
    assert old.status_code == 401  # old factor no longer valid
    assert "MFA_RESET" in db_session.scalars(select(AuditLog.event_type)).all()


def test_reset_admin_issues_new_active_secret(client, db_session, frozen_clock):
    first = seed_admin(db_session, login="adm@eps.local", name="A")
    out = reset_mfa(db_session, login="adm@eps.local")
    assert out["totp_secret"] != first["totp_secret"]
    challenge = client.post("/api/v1/auth/login", json={
        "login_identifier": "adm@eps.local", "password": first["password"]}
    ).json()["challenge_token"]
    old = mfa.code_for_step(first["totp_secret"], mfa.current_step())
    assert client.post("/api/v1/auth/login/mfa",
                       json={"challenge_token": challenge, "code": old}).status_code == 401
    new = mfa.code_for_step(out["totp_secret"], mfa.current_step())
    assert client.post("/api/v1/auth/login/mfa",
                       json={"challenge_token": challenge, "code": new}).status_code == 200


def test_reset_unknown_login(db_session):
    with pytest.raises(CliError):
        reset_mfa(db_session, login="nobody@example.test")
