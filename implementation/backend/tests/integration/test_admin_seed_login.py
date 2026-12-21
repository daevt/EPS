"""T042 — a seeded Admin logs in with the printed TOTP secret and holds all permissions."""

from app.cli import seed_admin
from app.modules.auth import mfa
from app.modules.users.models import PERMISSIONS


def test_seeded_admin_logs_in_with_all_permissions(client, db_session):
    out = seed_admin(db_session, login="admin@eps.local", name="Admin One")
    r = client.post("/api/v1/auth/login",
                    json={"login_identifier": "admin@eps.local", "password": out["password"]})
    assert r.status_code == 200
    code = mfa.code_for_step(out["totp_secret"], mfa.current_step())
    r = client.post("/api/v1/auth/login/mfa",
                    json={"challenge_token": r.json()["challenge_token"], "code": code})
    assert r.status_code == 200
    me = client.get("/api/v1/auth/me").json()
    assert me["role"] == "ADMIN"
    assert sorted(me["permissions"]) == sorted(PERMISSIONS)
    assert me["payout_destination"] is None
