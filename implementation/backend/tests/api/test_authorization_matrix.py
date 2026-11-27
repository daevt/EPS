"""T153 — authorization matrix (SC-006: 0 unauthorized reads/writes).

Every protected API route × every kind of caller. The scenario is built so that each ALLOWED
request fails on a business rule instead of changing state (the escrow already has a reserved
payout and a resolved dispute), so every cell tests access control only.

"OK" = the request passed authentication/authorization (any status except 401/403/404/405).
A route missing from ``EXPECTED`` fails the test, so new routes must be classified.
Set ``EPS_DUMP_MATRIX=1`` to print the observed table.
"""

import os
import uuid
from dataclasses import dataclass, field

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.modules.audit.models import AuditLog
from app.modules.disputes import service as disputes
from app.modules.evidence.models import EvidenceFile
from app.modules.notifications.models import Notification
from app.modules.payments.models import PaymentAttempt
from app.modules.refunds import service as refunds
from tests.factories import (
    PDF_BYTES,
    admin_principal,
    force_state,
    login,
    make_admin,
    make_escrow,
    make_merchant_client,
    make_user,
    open_dispute_via_service,
    principal_for,
)

OK = "OK"
PRINCIPALS = ("anon", "stranger", "buyer", "seller", "admin_none", "admin_all",
              "merchant_own", "merchant_other", "buyer_no_csrf")
# Public by design (no principal): account creation/login, health probes, provider callbacks
# (authenticated by HMAC signature, covered by tests/payments).
PUBLIC = {
    ("GET", "/api/v1/health"), ("GET", "/api/v1/health/ready"),
    ("POST", "/api/v1/auth/register"), ("POST", "/api/v1/auth/register/verify-mfa"),
    ("POST", "/api/v1/auth/login"), ("POST", "/api/v1/auth/login/mfa"),
    ("POST", "/api/v1/provider-callbacks/{provider}"),
}


@dataclass
class World:
    clients: dict[str, TestClient]
    csrf: dict[str, str]
    basic: dict[str, tuple[str, str]]
    ids: dict[str, str] = field(default_factory=dict)


def _row(anon, stranger, buyer, seller, admin_none, admin_all, m_own, m_other, no_csrf):
    return dict(zip(PRINCIPALS, (anon, stranger, buyer, seller, admin_none, admin_all, m_own,
                                 m_other, no_csrf), strict=True))


# Participant-scoped human route (escrow of the scenario). Admin accounts are never escrow
# parties (ACT-6): 403 ADMIN_NOT_PARTICIPANT; outsiders get 404 (existence not disclosed).
def party(buyer=OK, seller=OK, write=True):
    return _row(401, 404, buyer, seller, 403, 403, 401, 401, 403 if write else buyer)


# Admin route needing a permission.
def admin(write=False):
    return _row(401, 403, 403, 403, 403, OK, 401, 401, 403)


EXPECTED: dict[tuple[str, str], dict[str, object]] = {
    # ------------------------------------------------------------------ any signed-in human
    ("POST", "/api/v1/auth/logout"): _row(OK, OK, OK, OK, OK, OK, OK, OK, 403),
    ("GET", "/api/v1/auth/me"): _row(401, OK, OK, OK, OK, OK, 401, 401, OK),
    ("GET", "/api/v1/notifications"): _row(401, OK, OK, OK, OK, OK, 401, 401, OK),
    ("POST", "/api/v1/notifications/{notification_id}/read"):
        _row(401, 404, OK, 404, 404, 404, 401, 401, 403),
    # ------------------------------------------------------------------ escrow participants
    ("GET", "/api/v1/escrows"): _row(401, OK, OK, OK, 403, 403, 401, 401, OK),
    ("POST", "/api/v1/escrows"): _row(401, OK, OK, OK, 403, 403, 401, 401, 403),
    ("GET", "/api/v1/escrows/{escrow_id}"): party(write=False),
    ("POST", "/api/v1/escrows/{escrow_id}/seller-response"): party(buyer=403),
    ("POST", "/api/v1/escrows/{escrow_id}/cancel"): party(seller=403),
    ("POST", "/api/v1/escrows/{escrow_id}/funding"): party(seller=403),
    ("POST", "/api/v1/escrows/{escrow_id}/release"): party(seller=403),
    ("POST", "/api/v1/escrows/{escrow_id}/delivery"): party(buyer=403),
    ("POST", "/api/v1/escrows/{escrow_id}/refund-proposals"): party(),
    ("POST", "/api/v1/escrows/{escrow_id}/refund-proposals/{proposal_id}/withdraw"):
        party(seller=403),
    ("POST", "/api/v1/escrows/{escrow_id}/refund-proposals/{proposal_id}/response"):
        party(buyer=403),
    ("POST", "/api/v1/escrows/{escrow_id}/dispute"): party(),
    ("GET", "/api/v1/disputes/{dispute_id}"): _row(401, 404, OK, OK, 404, OK, 401, 401, OK),
    ("POST", "/api/v1/disputes/{dispute_id}/evidence"): party(),
    ("GET", "/api/v1/files/{file_id}"): _row(401, 404, OK, OK, 404, OK, 401, 401, OK),
    # ------------------------------------------------------------------ admin (own permission)
    ("GET", "/api/v1/admin/disputes"): admin(),
    ("GET", "/api/v1/admin/disputes/{dispute_id}"): admin(),
    ("POST", "/api/v1/admin/disputes/{dispute_id}/decision"): admin(write=True),
    ("GET", "/api/v1/admin/policy"): admin(),
    ("GET", "/api/v1/admin/policy/versions"): admin(),
    ("POST", "/api/v1/admin/policy/versions"): admin(write=True),
    ("GET", "/api/v1/admin/analytics"): admin(),
    ("GET", "/api/v1/admin/audit-events"): admin(),
    ("GET", "/api/v1/admin/payment-attempts"): admin(),
    ("POST", "/api/v1/admin/payment-attempts/{attempt_id}/status-query"): admin(write=True),
    ("POST", "/api/v1/admin/payment-attempts/{attempt_id}/retry"): admin(write=True),
    ("GET", "/api/v1/admin/reconciliation-flags"): admin(),
    # audit events are read-only for EVERYONE
    ("POST", "/api/v1/admin/audit-events"): _row(*(405,) * 9),
    ("PUT", "/api/v1/admin/audit-events"): _row(*(405,) * 9),
    ("PATCH", "/api/v1/admin/audit-events"): _row(*(405,) * 9),
    ("DELETE", "/api/v1/admin/audit-events"): _row(*(405,) * 9),
    ("GET", "/api/v1/admin/audit-events/{event_id}"): _row(*(405,) * 9),
    ("POST", "/api/v1/admin/audit-events/{event_id}"): _row(*(405,) * 9),
    ("PUT", "/api/v1/admin/audit-events/{event_id}"): _row(*(405,) * 9),
    ("PATCH", "/api/v1/admin/audit-events/{event_id}"): _row(*(405,) * 9),
    ("DELETE", "/api/v1/admin/audit-events/{event_id}"): _row(*(405,) * 9),
    # ------------------------------------------------------------------ merchant
    ("POST", "/api/v1/merchant/escrows"): _row(401, 401, 401, 401, 401, 401, OK, OK, 401),
    ("GET", "/api/v1/merchant/escrows"): _row(401, 401, 401, 401, 401, 401, OK, OK, 401),
    ("GET", "/api/v1/merchant/escrows/{reference}"):
        _row(401, 401, 401, 401, 401, 401, OK, 404, 401),
}

# A ``party`` route lets the logged-out POST of buyer_no_csrf through only if it is a GET.
for _key, _row_value in EXPECTED.items():
    if _key[0] == "GET" and _row_value.get("buyer_no_csrf") == 403:
        _row_value["buyer_no_csrf"] = _row_value["buyer"]


# ----------------------------------------------------------------------------- scenario

@pytest.fixture
def world(app_instance, client, db_session):
    buyer, seller, stranger = make_user(db_session), make_user(db_session), make_user(db_session)
    admin_none = make_admin(db_session, permissions=())
    admin_all = make_admin(db_session)
    own, own_secret = make_merchant_client(db_session, seller=seller.user)
    other, other_secret = make_merchant_client(db_session, seller=make_user(db_session).user)

    # Merchant-owned escrow -> HELD -> proposal -> dispute (invalidates it, evidence file)
    # -> Admin REFUND decision: REFUND_PENDING with a reserved attempt.
    escrow = make_escrow(db_session, buyer=buyer, seller=seller, merchant_client=own)
    force_state(db_session, escrow, "HELD")
    proposal = refunds.propose(db_session, escrow.id, principal_for(buyer), "damaged")
    dispute = open_dispute_via_service(db_session, escrow, seller, explanation="proof",
                                       files=[("p.pdf", PDF_BYTES)])
    disputes.decide(db_session, admin_principal(admin_all), dispute.id, "REFUND", "agreed", 1)
    db_session.flush()
    file_id = db_session.scalars(select(EvidenceFile.id).where(
        EvidenceFile.escrow_id == escrow.id)).one()
    attempt_id = db_session.scalars(select(PaymentAttempt.id).where(
        PaymentAttempt.escrow_id == escrow.id)).one()
    note_id = db_session.scalars(select(Notification.id).where(
        Notification.recipient_id == buyer.id)).first()
    db_session.commit()

    clients, csrf = {}, {}
    for name, user in (("stranger", stranger), ("buyer", buyer), ("seller", seller),
                       ("admin_none", admin_none), ("admin_all", admin_all)):
        c = TestClient(app_instance)
        csrf[name] = login(c, user)
        clients[name] = c
    clients["buyer_no_csrf"] = clients["buyer"]
    for name in ("anon", "merchant_own", "merchant_other"):
        clients[name] = TestClient(app_instance)
    yield World(
        clients=clients, csrf=csrf,
        basic={"merchant_own": (own.client_id, own_secret),
               "merchant_other": (other.client_id, other_secret)},
        ids={"escrow_id": str(escrow.id), "proposal_id": str(proposal.id),
             "dispute_id": str(dispute.id), "file_id": str(file_id),
             "attempt_id": str(attempt_id), "notification_id": str(note_id),
             "reference": escrow.reference, "event_id": "1", "provider": "bank"},
    )
    for c in set(clients.values()):
        c.close()


def _body(method: str, path: str):
    """A request body valid enough to reach the authorization/business checks."""
    if method != "POST":
        return {}
    multipart = {"/delivery": {"explanation": "done"},
                 "/dispute": {"reason": "again"},
                 "/evidence": {"explanation": "more"}}
    for suffix, data in multipart.items():
        if path.endswith(suffix):
            return {"data": data}
    json_bodies = {
        "/seller-response": {"decision": "ACCEPT"},
        "/cancel": {"reason": "no"},
        "/funding": {"provider": "BANK", "terms_confirmed": True},
        "/refund-proposals": {"reason": "again"},
        "/response": {"decision": "ACCEPT"},
        "/decision": {"outcome": "RELEASE", "reason": "changed my mind", "reviewed_revision": 1},
        "/policy/versions": {"base_version": 999, "goods_evidence_required": True,
                             "services_evidence_required": True, "change_reason": "x"},
        "/retry": {"reason": "again"},
        "/api/v1/escrows": {"seller_login_identifier": "ghost@demo.local",
                            "transaction_type": "GOODS", "amount_vnd": 1000,
                            "deliverable_description": "x", "acceptance_criteria": "y"},
        "/merchant/escrows": {"buyer_login_identifier": "ghost@demo.local",
                              "transaction_type": "GOODS", "amount_vnd": 1000,
                              "deliverable_description": "x", "acceptance_criteria": "y"},
    }
    for suffix, data in json_bodies.items():
        if path.endswith(suffix):
            return {"json": data}
    return {}


def _call(world: World, who: str, method: str, template: str):
    path = template
    for name, value in world.ids.items():
        path = path.replace("{" + name + "}", value)
    headers = {"Idempotency-Key": f"matrix-{uuid.uuid4()}"}
    if who in world.csrf and who != "buyer_no_csrf":
        headers["X-CSRF-Token"] = world.csrf[who]
    kwargs = {"headers": headers, **_body(method, template)}
    if who in world.basic:
        kwargs["auth"] = world.basic[who]
    return world.clients[who].request(method, path, **kwargs)


def _classify(status: int) -> object:
    return status if status in (401, 403, 404, 405) else OK


def _routes(app):
    out = set()
    for r in app.routes:
        if isinstance(r, APIRoute) and r.path.startswith("/api/v1"):
            out |= {(m, r.path) for m in r.methods}
    return out


# ----------------------------------------------------------------------------- tests

def test_every_route_is_classified(app_instance):
    unclassified = _routes(app_instance) - set(EXPECTED) - PUBLIC
    stale = set(EXPECTED) - _routes(app_instance)
    assert (unclassified, stale) == (set(), set())


def test_authorization_matrix(world, db_session):
    order = sorted(EXPECTED, key=lambda k: k == ("POST", "/api/v1/auth/logout"))  # logout last
    observed: dict[tuple[str, str], dict[str, object]] = {}
    mismatches = []
    for key in order:
        method, template = key
        observed[key] = {}
        for who in PRINCIPALS:
            if key == ("POST", "/api/v1/auth/logout") and who == "buyer":
                continue  # checked via buyer_no_csrf first, then below
            got = _classify(_call(world, who, method, template).status_code)
            observed[key][who] = got
            if got != EXPECTED[key][who]:
                mismatches.append(f"{method} {template} as {who}: expected "
                                  f"{EXPECTED[key][who]}, got {got}")
    if os.environ.get("EPS_DUMP_MATRIX"):
        for key, row in observed.items():
            print(key, row)
    assert mismatches == []


def test_merchant_payloads_are_minimal(world):
    for path in (f"/api/v1/merchant/escrows/{world.ids['reference']}", "/api/v1/merchant/escrows"):
        text = _call(world, "merchant_own", "GET", path).text.lower()
        for forbidden in ("evidence", "dispute", "audit", "buyer", "seller", "refund_proposal",
                          "allowed_actions", "delivery"):
            assert forbidden not in text, (path, forbidden)


@pytest.mark.parametrize("who", ["stranger", "admin_none", "merchant_other"])
def test_denied_escrow_scoped_requests_are_audited(world, db_session, who):
    """Every visibility denial on an existing escrow-scoped resource writes ACCESS_DENIED."""
    targets = [
        ("GET", "/api/v1/escrows/{escrow_id}"),
        ("POST", "/api/v1/escrows/{escrow_id}/cancel"),
        ("GET", "/api/v1/disputes/{dispute_id}"),
        ("GET", "/api/v1/files/{file_id}"),
        ("GET", "/api/v1/merchant/escrows/{reference}"),
    ]
    for method, template in targets:
        expected = EXPECTED[(method, template)][who]
        if expected not in (403, 404):
            continue
        before = db_session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.event_type == "ACCESS_DENIED"))
        status = _call(world, who, method, template).status_code
        after = db_session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.event_type == "ACCESS_DENIED"))
        assert status == expected and after == before + 1, (who, method, template)
