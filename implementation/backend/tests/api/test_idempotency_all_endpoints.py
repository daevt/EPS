"""T155 — FR-028 on EVERY mutating endpoint that takes an Idempotency-Key.

For each endpoint (enumerated from the route table; a new one without a case fails):
1. missing key -> 422 IDEMPOTENCY_KEY_REQUIRED, nothing happens;
2. same key + same request -> identical status and body, ``Idempotent-Replayed: true``;
3. same key + different request -> 409 IDEMPOTENCY_KEY_REUSED;
4. same key used by a different actor -> handled independently (never a replay).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.core.idempotency import require_idempotency_key
from app.modules.payments import confirmation
from app.modules.payments.models import PaymentAttempt
from app.modules.refunds import service as refunds
from tests.factories import (
    force_state,
    login,
    make_admin,
    make_escrow,
    make_merchant_client,
    make_user,
    open_dispute_via_service,
    principal_for,
    record_delivery_via_service,
    result_for,
)


@dataclass
class Case:
    actor: TestClient
    method: str
    path: str
    kwargs: dict
    changed_path: str | None = None
    changed_kwargs: dict | None = None
    other: TestClient | None = None
    headers: dict = field(default_factory=dict)
    other_headers: dict = field(default_factory=dict)


def _human(app, db_session, user) -> tuple[TestClient, dict]:
    c = TestClient(app)
    return c, {"X-CSRF-Token": login(c, user)}


def _escrow(db_session, state, **kw):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller, **kw)
    if state != "AWAITING_SELLER":
        force_state(db_session, escrow, state)
    return buyer, seller, escrow


def _admin_case(app, db_session, permission, method, path, kwargs, changed_kwargs=None,
                changed_path=None):
    actor, h = _human(app, db_session, make_admin(db_session, permissions=(permission,)))
    other, oh = _human(app, db_session, make_admin(db_session, permissions=(permission,)))
    return Case(actor, method, path, kwargs, changed_path, changed_kwargs, other, h, oh)


def _party_case(app, db_session, actor_user, path, kwargs, changed_kwargs=None,
                changed_path=None):
    actor, h = _human(app, db_session, actor_user)
    other, oh = _human(app, db_session, make_user(db_session))
    return Case(actor, "POST", path, kwargs, changed_path, changed_kwargs, other, h, oh)


# ----------------------------------------------------------------------------- one per endpoint

def c_create(app, s):
    buyer, seller = make_user(s), make_user(s)
    body = {"seller_login_identifier": seller.login, "transaction_type": "GOODS",
            "amount_vnd": 1000, "deliverable_description": "x", "acceptance_criteria": "y"}
    return _party_case(app, s, buyer, "/api/v1/escrows", {"json": body},
                       {"json": {**body, "amount_vnd": 2000}})


def c_seller_response(app, s):
    _, seller, e = _escrow(s, "AWAITING_SELLER")
    return _party_case(app, s, seller, f"/api/v1/escrows/{e.id}/seller-response",
                       {"json": {"decision": "ACCEPT"}},
                       {"json": {"decision": "REJECT", "reason": "no"}})


def c_cancel(app, s):
    buyer, _, e = _escrow(s, "AWAITING_FUNDING")
    return _party_case(app, s, buyer, f"/api/v1/escrows/{e.id}/cancel",
                       {"json": {"reason": "changed my mind"}}, {"json": {"reason": "other"}})


def c_funding(app, s):
    buyer, _, e = _escrow(s, "AWAITING_FUNDING")
    return _party_case(app, s, buyer, f"/api/v1/escrows/{e.id}/funding",
                       {"json": {"provider": "BANK", "terms_confirmed": True}},
                       {"json": {"provider": "GATEWAY", "terms_confirmed": True}})


def c_release(app, s):
    buyer, seller, e = _escrow(s, "HELD")
    record_delivery_via_service(s, e, seller)
    second = make_escrow(s, buyer=buyer, seller=seller)  # visible to the same Buyer
    force_state(s, second, "HELD")
    return _party_case(app, s, buyer, f"/api/v1/escrows/{e.id}/release", {},
                       changed_path=f"/api/v1/escrows/{second.id}/release")


def c_delivery(app, s):
    _, seller, e = _escrow(s, "HELD")
    return _party_case(app, s, seller, f"/api/v1/escrows/{e.id}/delivery",
                       {"data": {"explanation": "done"}}, {"data": {"explanation": "other"}})


def c_propose(app, s):
    buyer, _, e = _escrow(s, "HELD")
    return _party_case(app, s, buyer, f"/api/v1/escrows/{e.id}/refund-proposals",
                       {"json": {"reason": "damaged"}}, {"json": {"reason": "late"}})


def c_withdraw(app, s):
    buyer, _, e = _escrow(s, "HELD")
    p = refunds.propose(s, e.id, principal_for(buyer), "damaged")
    return _party_case(app, s, buyer, f"/api/v1/escrows/{e.id}/refund-proposals/{p.id}/withdraw",
                       {}, changed_path=f"/api/v1/escrows/{e.id}/refund-proposals/"
                                        f"{uuid.uuid4()}/withdraw")


def c_respond(app, s):
    buyer, seller, e = _escrow(s, "HELD")
    p = refunds.propose(s, e.id, principal_for(seller), "cannot deliver")
    return _party_case(app, s, buyer, f"/api/v1/escrows/{e.id}/refund-proposals/{p.id}/response",
                       {"json": {"decision": "REJECT"}}, {"json": {"decision": "ACCEPT"}})


def c_dispute(app, s):
    buyer, _, e = _escrow(s, "HELD")
    return _party_case(app, s, buyer, f"/api/v1/escrows/{e.id}/dispute",
                       {"data": {"reason": "never arrived"}}, {"data": {"reason": "broken"}})


def c_evidence(app, s):
    buyer, seller, e = _escrow(s, "HELD")
    d = open_dispute_via_service(s, e, buyer)
    return _party_case(app, s, seller, f"/api/v1/disputes/{d.id}/evidence",
                       {"data": {"explanation": "receipt"}}, {"data": {"explanation": "photo"}})


def c_decision(app, s):
    buyer, _, e = _escrow(s, "HELD")
    d = open_dispute_via_service(s, e, buyer)
    body = {"outcome": "REFUND", "reason": "no delivery", "reviewed_revision": 0}
    return _admin_case(app, s, "DISPUTE_RESOLVE", "POST",
                       f"/api/v1/admin/disputes/{d.id}/decision",
                       {"json": body}, {"json": {**body, "outcome": "RELEASE"}})


def c_policy(app, s):
    body = {"base_version": 1, "goods_evidence_required": True,
            "services_evidence_required": True, "change_reason": "photos"}
    return _admin_case(app, s, "POLICY_MANAGE", "POST", "/api/v1/admin/policy/versions",
                       {"json": body}, {"json": {**body, "services_evidence_required": False}})


def _payout(s, fail=False):
    buyer, seller, e = _escrow(s, "HELD")
    record_delivery_via_service(s, e, seller)
    from app.modules.escrow import service as escrow_service

    _, attempt_id = escrow_service.confirm_release(s, e.id, principal_for(buyer))
    attempt = s.get(PaymentAttempt, attempt_id)
    if fail:
        confirmation.apply(s, result_for(attempt, "FAILED"))
    return attempt


def c_status_query(app, s):
    a, b = _payout(s, fail=True), _payout(s, fail=True)
    return _admin_case(app, s, "RECONCILE", "POST",
                       f"/api/v1/admin/payment-attempts/{a.id}/status-query", {},
                       changed_path=f"/api/v1/admin/payment-attempts/{b.id}/status-query")


def c_retry(app, s):
    a = _payout(s, fail=True)
    return _admin_case(app, s, "RECONCILE", "POST", f"/api/v1/admin/payment-attempts/{a.id}/retry",
                       {"json": {"reason": "bank failure"}}, {"json": {"reason": "other"}})


def c_merchant(app, s):
    seller, buyer = make_user(s), make_user(s)
    own, own_secret = make_merchant_client(s, seller=seller.user)
    other, other_secret = make_merchant_client(s, seller=seller.user)
    body = {"buyer_login_identifier": buyer.login, "transaction_type": "GOODS",
            "amount_vnd": 1000, "deliverable_description": "x", "acceptance_criteria": "y"}
    actor, other_client = TestClient(app), TestClient(app)
    actor.auth = (own.client_id, own_secret)
    other_client.auth = (other.client_id, other_secret)
    return Case(actor, "POST", "/api/v1/merchant/escrows", {"json": body},
                changed_kwargs={"json": {**body, "amount_vnd": 2000}}, other=other_client)


CASES: dict[str, Callable] = {
    "/api/v1/escrows": c_create,
    "/api/v1/escrows/{escrow_id}/seller-response": c_seller_response,
    "/api/v1/escrows/{escrow_id}/cancel": c_cancel,
    "/api/v1/escrows/{escrow_id}/funding": c_funding,
    "/api/v1/escrows/{escrow_id}/release": c_release,
    "/api/v1/escrows/{escrow_id}/delivery": c_delivery,
    "/api/v1/escrows/{escrow_id}/refund-proposals": c_propose,
    "/api/v1/escrows/{escrow_id}/refund-proposals/{proposal_id}/withdraw": c_withdraw,
    "/api/v1/escrows/{escrow_id}/refund-proposals/{proposal_id}/response": c_respond,
    "/api/v1/escrows/{escrow_id}/dispute": c_dispute,
    "/api/v1/disputes/{dispute_id}/evidence": c_evidence,
    "/api/v1/admin/disputes/{dispute_id}/decision": c_decision,
    "/api/v1/admin/policy/versions": c_policy,
    "/api/v1/admin/payment-attempts/{attempt_id}/status-query": c_status_query,
    "/api/v1/admin/payment-attempts/{attempt_id}/retry": c_retry,
    "/api/v1/merchant/escrows": c_merchant,
}


def _keyed_routes(app) -> set[str]:
    out = set()
    for r in app.routes:
        if isinstance(r, APIRoute) and any(d.call is require_idempotency_key
                                           for d in r.dependant.dependencies):
            out.add(r.path)
    return out


def test_every_keyed_endpoint_has_a_case(app_instance):
    assert _keyed_routes(app_instance) == set(CASES)


@pytest.mark.parametrize("route", sorted(CASES))
def test_idempotency_contract(route, app_instance, client, db_session, fake_providers):
    case = CASES[route](app_instance, db_session)
    db_session.commit()

    def send(c, path, kwargs, headers, key=None):
        h = {**headers, **({"Idempotency-Key": key} if key else {})}
        return c.request(case.method, path, headers=h, **kwargs)

    # 1. missing key
    r = send(case.actor, case.path, case.kwargs, case.headers)
    assert r.status_code == 422 and r.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED", r.text

    key = f"idem-{uuid.uuid4()}"
    first = send(case.actor, case.path, case.kwargs, case.headers, key)
    assert first.status_code < 300, (route, first.status_code, first.text)
    assert "Idempotent-Replayed" not in first.headers

    # 2. identical repeat -> stored result
    again = send(case.actor, case.path, case.kwargs, case.headers, key)
    assert again.headers.get("Idempotent-Replayed") == "true"
    assert (again.status_code, again.json()) == (first.status_code, first.json())

    # 3. same key, different request
    changed = send(case.actor, case.changed_path or case.path,
                   case.changed_kwargs if case.changed_kwargs is not None else case.kwargs,
                   case.headers, key)
    assert changed.status_code == 409 and changed.json()["code"] == "IDEMPOTENCY_KEY_REUSED", \
        (route, changed.status_code, changed.text)

    # 4. same key, another actor -> independent (never the first actor's stored result)
    other = send(case.other, case.path, case.kwargs, case.other_headers, key)
    assert other.headers.get("Idempotent-Replayed") is None
    assert other.json().get("code") != "IDEMPOTENCY_KEY_REUSED"
