"""T044 — RBAC dependencies: permissions (FR-075), Admin not a participant (ACT-6), CSRF.

Uses probe routes on a test app instance; denials must leave an ACCESS_DENIED audit row.
"""

import pytest
from fastapi import Depends
from sqlalchemy import select

from app.modules.audit.models import AuditLog
from app.modules.auth.deps import require_participant_user, require_permission, require_role
from app.modules.users.models import PERMISSIONS
from tests.factories import login, make_admin, make_user


@pytest.fixture
def probes(app_instance):
    for perm in PERMISSIONS:
        app_instance.add_api_route(
            f"/api/v1/_probe/perm/{perm}",
            lambda p=Depends(require_permission(perm)): {"ok": True}, methods=["GET"])
    app_instance.add_api_route("/api/v1/_probe/participant",
                               lambda p=Depends(require_participant_user): {"ok": True},
                               methods=["GET", "POST"])
    app_instance.add_api_route("/api/v1/_probe/admin-role",
                               lambda p=Depends(require_role("ADMIN")): {"ok": True},
                               methods=["GET"])


def _denials(db_session) -> list[AuditLog]:
    return list(db_session.scalars(
        select(AuditLog).where(AuditLog.event_type == "ACCESS_DENIED")))


@pytest.mark.parametrize("perm", PERMISSIONS)
def test_each_permission_is_checked_individually(client, probes, db_session, perm):
    others = tuple(p for p in PERMISSIONS if p != perm)
    admin = make_admin(db_session, permissions=others)
    login(client, admin)
    r = client.get(f"/api/v1/_probe/perm/{perm}")
    assert r.status_code == 403 and r.json()["code"] == "PERMISSION_REQUIRED"
    denial = _denials(db_session)[-1]
    assert denial.actor_type == "ADMIN" and perm in denial.reason
    for granted in others:
        assert client.get(f"/api/v1/_probe/perm/{granted}").status_code == 200


def test_ordinary_user_denied_admin_endpoints(client, probes, db_session):
    login(client, make_user(db_session))
    assert client.get("/api/v1/_probe/perm/AUDIT_VIEW").status_code == 403
    assert client.get("/api/v1/_probe/admin-role").json()["code"] == "ROLE_REQUIRED"
    assert len(_denials(db_session)) == 2


def test_admin_denied_participant_endpoints(client, probes, db_session):
    login(client, make_admin(db_session))
    r = client.get("/api/v1/_probe/participant")
    assert r.status_code == 403 and r.json()["code"] == "ADMIN_NOT_PARTICIPANT"
    assert _denials(db_session)


def test_participant_endpoint_allows_ordinary_user_and_requires_csrf(client, probes, db_session):
    csrf = login(client, make_user(db_session))
    assert client.get("/api/v1/_probe/participant").status_code == 200
    assert client.post("/api/v1/_probe/participant").json()["code"] == "CSRF_INVALID"
    assert client.post("/api/v1/_probe/participant",
                       headers={"X-CSRF-Token": csrf}).status_code == 200


def test_unauthenticated_gets_401(client, probes):
    assert client.get("/api/v1/_probe/participant").status_code == 401
    assert client.get("/api/v1/_probe/perm/AUDIT_VIEW").status_code == 401
