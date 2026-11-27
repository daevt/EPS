"""T123 — A2 Configure Escrow Policy Parameters: A2-AC1…AC5, FR-070."""

import threading

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.modules.audit.models import AuditLog
from app.modules.policy import service as policy
from app.modules.policy.models import PolicyVersion
from tests.factories import login, make_admin, make_escrow, make_user


@pytest.fixture
def csrf(client, db_session):
    return login(client, make_admin(db_session, permissions=("POLICY_MANAGE",)))


def _publish(client, csrf, base=1, goods=True, services=True, reason="Require photos",
             key="policy-0001", **extra):
    return client.post("/api/v1/admin/policy/versions",
                       json={"base_version": base, "goods_evidence_required": goods,
                             "services_evidence_required": services,
                             "change_reason": reason, **extra},
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


def _versions(db_session):
    return db_session.scalar(select(func.count()).select_from(PolicyVersion))


def test_defaults(client, csrf):  # A2-AC5
    body = client.get("/api/v1/admin/policy").json()
    assert (body["version"], body["goods_evidence_required"],
            body["services_evidence_required"]) == (1, False, True)


def test_publish_applies_only_to_later_escrows(client, db_session, csrf):  # A2-AC1
    seller = make_user(db_session)
    before = make_escrow(db_session, seller=seller, transaction_type="GOODS")
    r = _publish(client, csrf)
    assert r.status_code == 201, r.text
    assert (r.json()["version"], r.json()["goods_evidence_required"]) == (2, True)
    after = make_escrow(db_session, seller=seller, transaction_type="GOODS")
    from app.modules.escrow import service as escrow_service

    assert escrow_service.evidence_required(db_session, before) is False
    assert escrow_service.evidence_required(db_session, after) is True
    event = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "POLICY_VERSION_PUBLISHED")).one()
    assert event.details["before"] == {"goods_evidence_required": False,
                                       "services_evidence_required": True}
    assert event.details["after"]["goods_evidence_required"] is True
    assert (event.previous_state, event.new_state, event.reason) == ("1", "2",
                                                                      "Require photos")
    history = client.get("/api/v1/admin/policy/versions").json()
    assert [v["version"] for v in history] == [2, 1]


def test_identical_settings_publish_nothing(client, db_session, csrf):  # A2-AC2
    r = _publish(client, csrf, goods=False, services=True)
    assert r.status_code == 200 and r.json()["version"] == 1
    assert _versions(db_session) == 1
    assert db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "POLICY_VERSION_PUBLISHED")).all() == []


def test_stale_base_rejected(client, db_session, csrf):  # A2-AC3
    _publish(client, csrf)
    r = _publish(client, csrf, base=1, goods=False, services=False, key="policy-0002")
    assert r.status_code == 409 and r.json()["code"] == "STALE_POLICY_VERSION"
    assert _versions(db_session) == 2


@pytest.mark.parametrize("extra", [{"fee_percent": 2}, {"currency": "USD"},
                                   {"auto_release_days": 7}, {"milestones": []},
                                   {"split_allowed": True}])
def test_unsupported_settings_rejected(client, db_session, csrf, extra):  # A2-AC4
    assert _publish(client, csrf, **extra).status_code == 422
    assert _versions(db_session) == 1


@pytest.mark.parametrize("payload_change", [{"change_reason": "   "}, {"change_reason": ""},
                                            {"goods_evidence_required": "yes"},
                                            {"base_version": "1"}])
def test_invalid_input(client, db_session, csrf, payload_change):
    payload = {"base_version": 1, "goods_evidence_required": True,
               "services_evidence_required": True, "change_reason": "r", **payload_change}
    r = client.post("/api/v1/admin/policy/versions", json=payload,
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "policy-0001"})
    assert r.status_code == 422
    assert _versions(db_session) == 1


def test_repeat_replays(client, db_session, csrf):
    first = _publish(client, csrf)
    again = _publish(client, csrf)
    assert again.headers.get("Idempotent-Replayed") == "true" and again.json() == first.json()
    assert _versions(db_session) == 2


def test_permission_and_admin_viewed(client, db_session, frozen_clock):
    login(client, make_admin(db_session, permissions=("AUDIT_VIEW",)))
    assert client.get("/api/v1/admin/policy").status_code == 403
    assert client.get("/api/v1/admin/policy/versions").status_code == 403
    csrf = client.cookies["eps_csrf"]
    assert _publish(client, csrf).status_code == 403
    frozen_clock.advance(seconds=30)
    assert _publish(client, login(client, make_user(db_session))).status_code == 403
    assert _versions(db_session) == 1
    frozen_clock.advance(seconds=30)
    login(client, make_admin(db_session, permissions=("POLICY_MANAGE",)))
    client.get("/api/v1/admin/policy")
    client.get("/api/v1/admin/policy/versions")
    viewed = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "ADMIN_VIEWED")).all()
    assert sorted(v.details["operation"] for v in viewed) == ["admin.policy.current",
                                                              "admin.policy.versions"]


@pytest.mark.concurrency
def test_concurrent_publish_from_same_base(committed_db):  # A2-AC3 backstop
    with Session(committed_db) as s:
        admins = [make_admin(s, permissions=("POLICY_MANAGE",)) for _ in range(2)]
        s.commit()
        admin_ids = [a.id for a in admins]
    barrier = threading.Barrier(2)
    results: list[str] = []

    def run(admin_id, goods):
        barrier.wait(5)
        with Session(committed_db) as s:
            try:
                policy.publish(s, admin_id=admin_id, base_version=1, goods=goods,
                               services=False, reason="race")
                s.commit()
                results.append("OK")
            except IntegrityError as exc:
                results.append(exc.orig.diag.constraint_name)
            except Conflict as exc:
                results.append(exc.code)

    threads = [threading.Thread(target=run, args=(admin_ids[0], True)),
               threading.Thread(target=run, args=(admin_ids[1], False))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)
    assert sorted(results) == ["OK", "uq_policy_versions_version"] or \
        sorted(results) == ["OK", "STALE_POLICY_VERSION"]
    with Session(committed_db) as s:
        assert s.scalar(select(func.max(PolicyVersion.version))) == 2
