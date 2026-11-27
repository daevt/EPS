"""T159 — security hardening: cookie flags, CSRF on every mutating session route, no secrets
in logs or audit details, Argon2id hashes, TOTP replay rejection, provider signature window."""

import logging
import time

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import select

from app.cli import seed_admin, seed_merchant
from app.config import get_settings
from app.modules.audit.models import AuditLog
from app.modules.auth.deps import current_human
from app.modules.payments.providers import signing
from app.modules.users.models import User
from tests.factories import current_code, login, make_user


def _all_dependency_calls(dependant):
    for d in dependant.dependencies:
        yield d.call
        yield from _all_dependency_calls(d)


# ----------------------------------------------------------------------------- cookies

@pytest.mark.parametrize("secure", [False, True])
def test_session_cookie_flags(client, db_session, monkeypatch, secure):
    monkeypatch.setattr(get_settings(), "COOKIE_SECURE", secure)
    user = make_user(db_session)
    r = client.post("/api/v1/auth/login", json={"login_identifier": user.login,
                                                "password": user.password})
    r = client.post("/api/v1/auth/login/mfa", json={"challenge_token": r.json()["challenge_token"],
                                                    "code": current_code(user.totp_secret)})
    cookies = {c.split("=", 1)[0]: c.lower() for c in r.headers.get_list("set-cookie")}
    session, csrf = cookies["eps_session"], cookies["eps_csrf"]
    assert "httponly" in session and "samesite=lax" in session and "path=/" in session
    assert "httponly" not in csrf  # double-submit: readable by the SPA, not a credential
    assert "samesite=lax" in csrf
    assert ("secure" in session) is secure and ("secure" in csrf) is secure


# ----------------------------------------------------------------------------- CSRF

def test_every_mutating_session_route_requires_csrf(app_instance, client, db_session):
    """Enumerated from the route table: any non-GET route depending on the human session
    rejects a request whose X-CSRF-Token is missing or wrong (403 CSRF_INVALID)."""
    routes = [r for r in app_instance.routes if isinstance(r, APIRoute)
              and current_human in set(_all_dependency_calls(r.dependant))
              and r.methods - {"GET", "HEAD"}]
    assert len(routes) >= 15
    login(client, make_user(db_session))
    for r in routes:
        method = sorted(r.methods - {"GET", "HEAD"})[0]
        path = r.path
        for name in r.param_convertors:
            path = path.replace("{" + name + "}", "00000000-0000-4000-8000-000000000000")
        for header in ({}, {"X-CSRF-Token": "forged-token"}):
            resp = client.request(method, path,
                                  headers={**header, "Idempotency-Key": "csrf-test-1"})
            assert resp.status_code == 403 and resp.json()["code"] == "CSRF_INVALID", (method, path)


# ----------------------------------------------------------------------------- secrets

def test_no_secrets_in_logs_or_audit(client, db_session, caplog):
    caplog.set_level(logging.DEBUG)
    password = "Very-Secret-Pass-42"
    r = client.post("/api/v1/auth/register", json={"login_identifier": "fresh@demo.local",
                                                   "display_name": "Fresh", "password": password})
    enrollment = r.json()
    secret = enrollment["otpauth_uri"].split("secret=")[1].split("&")[0]
    code = current_code(secret)
    client.post("/api/v1/auth/register/verify-mfa",
                json={"enrollment_token": enrollment["enrollment_token"], "code": code})
    r = client.post("/api/v1/auth/login", json={"login_identifier": "fresh@demo.local",
                                                "password": password})
    challenge = r.json()["challenge_token"]
    client.post("/api/v1/auth/login", json={"login_identifier": "fresh@demo.local",
                                            "password": "Wrong-Password-99"})
    admin = seed_admin(db_session, login="ops@eps.local", name="Ops")
    merchant = seed_merchant(db_session, name="Shop", seller_login="fresh@demo.local")

    secrets_seen = [password, "Wrong-Password-99", secret, enrollment["enrollment_token"],
                    challenge, admin["password"], admin["totp_secret"], merchant["client_secret"]]
    secrets_seen += [c.value for c in client.cookies.jar]
    audit_text = " ".join(str((a.details, a.reason)) for a in db_session.scalars(select(AuditLog)))
    for value in secrets_seen:
        assert value not in caplog.text, "secret leaked into logs"
        assert value not in audit_text, "secret leaked into audit details"


def test_passwords_are_argon2id(db_session):
    user = make_user(db_session)
    stored = db_session.get(User, user.id).password_hash
    assert stored.startswith("$argon2id$") and user.password not in stored


# ----------------------------------------------------------------------------- TOTP replay

def test_totp_code_cannot_be_replayed(client, db_session, frozen_clock):
    user = make_user(db_session)
    login(client, user)  # uses the current 30 s step
    r = client.post("/api/v1/auth/login", json={"login_identifier": user.login,
                                                "password": user.password})
    r = client.post("/api/v1/auth/login/mfa", json={"challenge_token": r.json()["challenge_token"],
                                                    "code": current_code(user.totp_secret)})
    assert r.status_code == 401 and r.json()["code"] == "MFA_INVALID"


# ----------------------------------------------------------------------------- provider signatures

def test_provider_signature_time_window():
    secret = "s3cret"
    body = b'{"x":1}'
    max_age = get_settings().PROVIDER_SIGNATURE_MAX_AGE_SECONDS
    now = time.time()

    def headers(ts):
        return {"X-Provider-Timestamp": str(int(ts)), "X-Provider-Message-Id": "m",
                "X-Provider-Signature": signing.sign(secret, int(ts), body)}

    assert signing.verify(secret, headers(now), body, max_age, now=now)
    assert not signing.verify(secret, headers(now - max_age - 5), body, max_age, now=now)  # replay
    assert not signing.verify(secret, headers(now + 3600), body, max_age, now=now)  # future
    assert not signing.verify("other", headers(now), body, max_age, now=now)
    assert not signing.verify(secret, headers(now), b'{"x":2}', max_age, now=now)  # tampered
