"""T041 — U2 Login with MFA, U3 Logout, lockout (FR-008), session expiry, CSRF."""

from sqlalchemy import select

from app.modules.audit.models import AuditLog
from tests.factories import current_code, login, make_merchant_client, make_user

LOGIN = "/api/v1/auth/login"
MFA = "/api/v1/auth/login/mfa"
ME = "/api/v1/auth/me"
LOGOUT = "/api/v1/auth/logout"


def _password(client, user, password=None):
    return client.post(LOGIN, json={"login_identifier": user.login,
                                    "password": password or user.password})


def _events(db_session) -> list[str]:
    return list(db_session.scalars(select(AuditLog.event_type).order_by(AuditLog.id)))


def test_successful_login_creates_session_and_audits(client, db_session, frozen_clock):
    user = make_user(db_session)
    login(client, user)
    jar = client.cookies
    assert "eps_session" in jar and "eps_csrf" in jar
    me = client.get(ME).json()
    assert me["id"] == str(user.id) and me["role"] == "USER" and me["permissions"] == []
    assert "LOGIN_SUCCEEDED" in _events(db_session)
    # no secrets in the audit trail
    for row in db_session.scalars(select(AuditLog)):
        assert user.password not in str(row.details)


def test_wrong_password_is_generic_and_issues_no_challenge(client, db_session):
    user = make_user(db_session)
    r = _password(client, user, "wrong-password")
    assert r.status_code == 401 and r.json()["code"] == "INVALID_CREDENTIALS"
    unknown = client.post(LOGIN, json={"login_identifier": "ghost@example.test",
                                       "password": "whatever-1"})
    assert unknown.status_code == 401 and unknown.json()["code"] == "INVALID_CREDENTIALS"
    assert r.json()["detail"] == unknown.json()["detail"]


def test_inactive_or_disabled_account_cannot_login(client, db_session):
    for status in ("PENDING_MFA_ENROLLMENT", "DISABLED"):
        user = make_user(db_session, status=status)
        r = _password(client, user)
        assert r.status_code == 401 and r.json()["code"] == "INVALID_CREDENTIALS"


def test_invalid_expired_and_replayed_mfa(client, db_session, frozen_clock):
    user = make_user(db_session)
    challenge = _password(client, user).json()["challenge_token"]
    r = client.post(MFA, json={"challenge_token": challenge, "code": "000000"})
    assert r.status_code == 401 and r.json()["code"] == "MFA_INVALID"
    assert "eps_session" not in client.cookies
    # successful login, then replay of the same code on a new challenge
    code = current_code(user.totp_secret)
    r = client.post(MFA, json={"challenge_token": challenge, "code": code})
    assert r.status_code == 200
    challenge2 = _password(client, user).json()["challenge_token"]
    r = client.post(MFA, json={"challenge_token": challenge2, "code": code})
    assert r.status_code == 401 and r.json()["code"] == "MFA_INVALID"
    # expired challenge
    frozen_clock.advance(minutes=6)
    r = client.post(MFA, json={"challenge_token": challenge2,
                               "code": current_code(user.totp_secret)})
    assert r.status_code == 401 and r.json()["code"] == "CHALLENGE_INVALID"


def test_challenge_cannot_be_reused(client, db_session):
    user = make_user(db_session)
    challenge = _password(client, user).json()["challenge_token"]
    assert client.post(MFA, json={"challenge_token": challenge,
                                  "code": current_code(user.totp_secret)}).status_code == 200
    r = client.post(MFA, json={"challenge_token": challenge, "code": "123456"})
    assert r.json()["code"] == "CHALLENGE_INVALID"


def test_merchant_credentials_cannot_login_as_human(client, db_session):
    seller = make_user(db_session)
    merchant, secret = make_merchant_client(db_session, seller=seller.user)
    r = client.post(LOGIN, json={"login_identifier": merchant.client_id, "password": secret})
    assert r.status_code == 401 and r.json()["code"] == "INVALID_CREDENTIALS"


def test_lockout_after_five_password_failures_and_unlock(client, db_session, frozen_clock):
    user = make_user(db_session)
    codes = [_password(client, user, "wrong-pass").status_code for _ in range(5)]
    assert codes == [401, 401, 401, 401, 423]
    r = _password(client, user)  # correct password while locked
    assert r.status_code == 423 and r.json()["code"] == "ACCOUNT_LOCKED"
    assert "ACCOUNT_LOCKED" in _events(db_session)
    frozen_clock.advance(minutes=15, seconds=1)
    assert _password(client, user).status_code == 200


def test_mfa_failures_count_towards_lockout(client, db_session, frozen_clock):
    user = make_user(db_session)
    for _ in range(2):
        assert _password(client, user, "wrong-pass").status_code == 401
    challenge = _password(client, user).json()["challenge_token"]
    statuses = [client.post(MFA, json={"challenge_token": challenge, "code": "000000"}
                            ).status_code for _ in range(3)]
    assert statuses == [401, 401, 423]
    assert _password(client, user).status_code == 423


def test_success_resets_failure_counter(client, db_session, frozen_clock):
    user = make_user(db_session)
    for _ in range(4):
        _password(client, user, "wrong-pass")
    login(client, user)
    frozen_clock.advance(seconds=30)
    for _ in range(4):
        assert _password(client, user, "wrong-pass").status_code == 401


def test_logout_revokes_session_and_requires_csrf(client, db_session):
    user = make_user(db_session)
    csrf = login(client, user)
    r = client.post(LOGOUT)
    assert r.status_code == 403 and r.json()["code"] == "CSRF_INVALID"
    assert client.get(ME).status_code == 200
    stolen = client.cookies["eps_session"]
    r = client.post(LOGOUT, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 204
    assert "LOGOUT" in _events(db_session)
    client.cookies.set("eps_session", stolen)  # reuse of the old token is denied
    assert client.get(ME).status_code == 401


def test_logout_is_idempotent_for_missing_or_expired_sessions(client):
    assert client.post(LOGOUT).status_code == 204
    client.cookies.set("eps_session", "not-a-real-token")
    assert client.post(LOGOUT).status_code == 204


def test_idle_and_absolute_session_expiry(client, db_session, frozen_clock):
    user = make_user(db_session)
    login(client, user)
    frozen_clock.advance(minutes=29)
    assert client.get(ME).status_code == 200  # activity refreshes idle timer
    frozen_clock.advance(minutes=31)
    assert client.get(ME).status_code == 401  # idle timeout
    frozen_clock.advance(seconds=30)
    login(client, user)
    for _ in range(17):  # keep active every 29 min for > 8 h
        frozen_clock.advance(minutes=29)
        last = client.get(ME).status_code
    assert last == 401  # absolute lifetime reached


def test_mutating_request_without_csrf_is_rejected(client, db_session, app_instance):
    from fastapi import Depends

    from app.modules.auth.deps import current_human

    app_instance.add_api_route("/api/v1/_probe/mutate", lambda p=Depends(current_human): {},
                               methods=["POST"])
    user = make_user(db_session)
    csrf = login(client, user)
    assert client.post("/api/v1/_probe/mutate").json()["code"] == "CSRF_INVALID"
    assert client.post("/api/v1/_probe/mutate", headers={"X-CSRF-Token": "x"}).status_code == 403
    assert client.post("/api/v1/_probe/mutate", headers={"X-CSRF-Token": csrf}
                       ).status_code == 200
