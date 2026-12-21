"""T040 — U1 Register: U1-AC1…AC7, payout destination format."""

import re
import threading

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.modules.audit.models import AuditLog
from app.modules.auth import mfa
from app.modules.auth import repository as auth_repository
from app.modules.auth import service as auth_service
from app.modules.users.models import User
from tests.factories import make_user

REGISTER = "/api/v1/auth/register"
VERIFY = "/api/v1/auth/register/verify-mfa"


def _register(client, login="new@example.test", password="Strong-Pass-1", **extra):
    body = {"login_identifier": login, "display_name": "New Person", "password": password}
    body.update(extra)
    return client.post(REGISTER, json=body)


def _code_from(started: dict) -> str:
    secret = re.search(r"secret=([A-Z2-7]+)", started["otpauth_uri"]).group(1)
    return mfa.code_for_step(secret, mfa.current_step())


def test_register_starts_enrollment_and_account_stays_inactive(client, db_session):
    r = _register(client)
    assert r.status_code == 201
    body = r.json()
    assert body["otpauth_uri"].startswith("otpauth://totp/")
    assert body["qr_svg"].startswith("<svg")
    user = db_session.execute(select(User).where(User.login_identifier == "new@example.test")
                              ).scalar_one()
    assert (user.status, user.role) == ("PENDING_MFA_ENROLLMENT", "USER")
    # inactive account cannot log in
    r = client.post("/api/v1/auth/login",
                    json={"login_identifier": "new@example.test", "password": "Strong-Pass-1"})
    assert r.status_code == 401


def test_verify_activates_account_creates_destination_and_no_session(client, db_session):
    started = _register(client).json()
    r = client.post(VERIFY, json={"enrollment_token": started["enrollment_token"],
                                  "code": _code_from(started)})
    assert r.status_code == 200
    assert r.json() == {"status": "ACTIVE", "login_identifier": "new@example.test"}
    assert "eps_session" not in client.cookies
    assert client.get("/api/v1/auth/me").status_code == 401
    events = db_session.scalars(select(AuditLog.event_type)).all()
    assert {"ACCOUNT_REGISTERED", "MFA_ENROLLED"} <= set(events)
    # login works and shows the simulated payout destination
    r = client.post("/api/v1/auth/login",
                    json={"login_identifier": "new@example.test", "password": "Strong-Pass-1"})
    assert r.status_code == 200


@pytest.mark.parametrize("body,field", [
    ({"login_identifier": "not-an-email"}, "login_identifier"),
    ({"display_name": "   "}, "display_name"),
    ({"password": "short"}, "password"),
])
def test_invalid_input_rejected(client, db_session, body, field):
    payload = {"login_identifier": "bad@example.test", "display_name": "X",
               "password": "Strong-Pass-1"}
    payload.update(body)
    r = client.post(REGISTER, json=payload)
    assert r.status_code == 422
    assert db_session.scalar(select(func.count()).select_from(User)) == 0


def test_duplicate_identifier_rejected(client, db_session):
    make_user(db_session, login="taken@example.test")
    r = _register(client, login="TAKEN@example.test")
    assert r.status_code == 409 and r.json()["code"] == "IDENTIFIER_UNAVAILABLE"


@pytest.mark.parametrize("extra", [{"role": "ADMIN"}, {"permissions": ["AUDIT_VIEW"]},
                                   {"merchant": True}])
def test_privilege_fields_rejected(client, db_session, extra):
    r = _register(client, **extra)
    assert r.status_code == 422
    assert db_session.scalar(select(func.count()).select_from(User)) == 0


def test_invalid_mfa_keeps_account_inactive(client, db_session):
    started = _register(client).json()
    r = client.post(VERIFY, json={"enrollment_token": started["enrollment_token"],
                                  "code": "000000"})
    assert r.status_code == 400 and r.json()["code"] == "MFA_INVALID"
    user = db_session.execute(select(User)).scalar_one()
    assert user.status == "PENDING_MFA_ENROLLMENT"


def test_expired_enrollment_can_be_restarted(client, db_session, frozen_clock):
    started = _register(client).json()
    frozen_clock.advance(minutes=16)
    r = client.post(VERIFY, json={"enrollment_token": started["enrollment_token"],
                                  "code": _code_from(started)})
    assert r.status_code == 400 and r.json()["code"] == "ENROLLMENT_EXPIRED"
    # pending (not expired) registration blocks the identifier; expired one may restart
    restarted = _register(client)
    assert restarted.status_code == 201
    r = client.post(VERIFY, json={"enrollment_token": restarted.json()["enrollment_token"],
                                  "code": _code_from(restarted.json())})
    assert r.status_code == 200


def test_pending_unexpired_registration_blocks_identifier(client):
    _register(client)
    r = _register(client)
    assert r.status_code == 409 and r.json()["code"] == "IDENTIFIER_UNAVAILABLE"


def test_unknown_enrollment_token(client):
    r = client.post(VERIFY, json={"enrollment_token": "nope", "code": "123456"})
    assert r.status_code == 400 and r.json()["code"] == "ENROLLMENT_INVALID"


def test_destination_format(client, db_session):
    started = _register(client).json()
    client.post(VERIFY, json={"enrollment_token": started["enrollment_token"],
                              "code": _code_from(started)})
    r = client.post("/api/v1/auth/login",
                    json={"login_identifier": "new@example.test", "password": "Strong-Pass-1"})
    user = db_session.execute(select(User)).scalar_one()
    secret = mfa.decrypt_secret(
        auth_repository.mfa_for_user(db_session, user.id).secret_encrypted)
    # next step to avoid replay of the enrollment code
    code = mfa.code_for_step(secret, mfa.current_step() + 1)
    r = client.post("/api/v1/auth/login/mfa",
                    json={"challenge_token": r.json()["challenge_token"], "code": code})
    assert r.status_code == 200
    assert re.fullmatch(r"SIM-BANK-\d{12}", r.json()["payout_destination"])


@pytest.mark.concurrency
def test_concurrent_registration_creates_one_account(committed_db):
    barrier = threading.Barrier(4)
    outcomes: list[str] = []

    def worker():
        with Session(committed_db) as s:
            barrier.wait()
            try:
                auth_service.register_start(s, login_identifier="race@example.test",
                                            display_name="R", password="Strong-Pass-1")
                outcomes.append("ok")
            except Conflict:
                outcomes.append("conflict")

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert sorted(outcomes) == ["conflict", "conflict", "conflict", "ok"]
    with Session(committed_db) as s:
        assert s.scalar(select(func.count()).select_from(User)) == 1
