"""T057 — B1 Create Escrow: B1-AC1…AC7."""

import pytest
from sqlalchemy import func, select

from app.modules.audit.models import AuditLog
from app.modules.escrow.models import Escrow
from app.modules.notifications.models import Notification
from app.modules.policy.models import PolicySnapshot
from tests.factories import login, make_admin, make_user

URL = "/api/v1/escrows"


def _body(seller_login, **overrides):
    body = {"seller_login_identifier": seller_login, "transaction_type": "GOODS",
            "amount_vnd": 1_500_000, "deliverable_description": "10 ceramic cups",
            "acceptance_criteria": "All intact"}
    body.update(overrides)
    return body


@pytest.fixture
def buyer_session(client, db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    csrf = login(client, buyer)
    return buyer, seller, {"X-CSRF-Token": csrf}


def _post(client, headers, body, key="create-key-0001"):
    return client.post(URL, json=body, headers={**headers, "Idempotency-Key": key})


def _count(db_session):
    return db_session.scalar(select(func.count()).select_from(Escrow))


def test_create_success(client, db_session, buyer_session):
    buyer, seller, headers = buyer_session
    r = _post(client, headers, _body(seller.login))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["state"] == "AWAITING_SELLER" and body["my_role"] == "BUYER"
    assert body["amount_vnd"] == 1_500_000 and body["simulated"] is True
    assert body["policy_snapshot"] == {"version": 1, "evidence_required": False}
    assert body["allowed_actions"] == ["CANCEL"]  # B1-AC7: no FUND before S1
    escrow = db_session.get(Escrow, body["id"])
    from app.modules.users import service as users

    assert escrow.seller_destination_ref == users.payout_destination(db_session,
                                                                      seller.id).account_ref
    assert db_session.scalars(select(PolicySnapshot).where(
        PolicySnapshot.escrow_id == escrow.id)).one()
    note = db_session.scalars(select(Notification).where(
        Notification.recipient_id == seller.id)).one()
    assert note.type == "ESCROW_CREATED"
    events = db_session.scalars(select(AuditLog.event_type).where(
        AuditLog.escrow_id == escrow.id)).all()
    assert events == ["ESCROW_CREATED"]


def test_services_snapshot_requires_evidence(client, db_session, buyer_session):
    _, seller, headers = buyer_session
    r = _post(client, headers, _body(seller.login, transaction_type="SERVICES"))
    assert r.json()["policy_snapshot"]["evidence_required"] is True


@pytest.mark.parametrize("overrides", [
    {"amount_vnd": 0}, {"amount_vnd": -100}, {"amount_vnd": 1.5}, {"amount_vnd": "1000"},
    {"amount_vnd": True}, {"acceptance_criteria": ""}, {"deliverable_description": "x" * 4001},
    {"transaction_type": "CRYPTO"}, {"currency": "USD"}, {"buyer_id": "someone"},
])
def test_invalid_input_rejected(client, db_session, buyer_session, overrides):
    _, seller, headers = buyer_session
    r = _post(client, headers, _body(seller.login, **overrides))
    assert r.status_code == 422
    assert _count(db_session) == 0


def test_blank_text_rejected_by_service(client, db_session, buyer_session):
    _, seller, headers = buyer_session
    r = _post(client, headers, _body(seller.login, acceptance_criteria="   "))
    assert r.status_code == 422 and r.json()["code"] == "INVALID_TERMS"


def test_self_trade_rejected(client, db_session, buyer_session):
    buyer, _, headers = buyer_session
    r = _post(client, headers, _body(buyer.login))
    assert r.status_code == 422 and r.json()["code"] == "SELF_TRADE"


def test_admin_as_seller_rejected(client, db_session, buyer_session):
    _, _, headers = buyer_session
    admin = make_admin(db_session)
    r = _post(client, headers, _body(admin.login))
    assert r.status_code == 422 and r.json()["code"] == "ADMIN_PARTY"


@pytest.mark.parametrize("kind", ["unknown", "inactive"])
def test_unknown_or_inactive_seller(client, db_session, buyer_session, kind):
    _, _, headers = buyer_session
    login_id = ("ghost@example.test" if kind == "unknown"
                else make_user(db_session, status="PENDING_MFA_ENROLLMENT").login)
    r = _post(client, headers, _body(login_id))
    assert r.status_code == 422 and r.json()["code"] == "UNKNOWN_SELLER"


def test_same_key_same_body_returns_existing_escrow(client, db_session, buyer_session):
    _, seller, headers = buyer_session
    first = _post(client, headers, _body(seller.login))
    again = _post(client, headers, _body(seller.login))
    assert again.status_code == 201 and again.headers["Idempotent-Replayed"] == "true"
    assert again.json()["id"] == first.json()["id"]
    assert _count(db_session) == 1


def test_same_key_different_body_conflicts(client, db_session, buyer_session):
    _, seller, headers = buyer_session
    _post(client, headers, _body(seller.login))
    r = _post(client, headers, _body(seller.login, amount_vnd=2_000_000))
    assert r.status_code == 409 and r.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert _count(db_session) == 1


def test_missing_idempotency_key(client, buyer_session):
    _, seller, headers = buyer_session
    r = client.post(URL, json=_body(seller.login), headers=headers)
    assert r.status_code == 422 and r.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"


def test_admin_cannot_create(client, db_session):
    admin = make_admin(db_session)
    seller = make_user(db_session)
    csrf = login(client, admin)
    r = client.post(URL, json=_body(seller.login),
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "admin-key-01"})
    assert r.status_code == 403 and r.json()["code"] == "ADMIN_NOT_PARTICIPANT"


def test_unauthenticated(client, db_session):
    seller = make_user(db_session)
    r = client.post(URL, json=_body(seller.login), headers={"Idempotency-Key": "anon-key-01"})
    assert r.status_code == 401
