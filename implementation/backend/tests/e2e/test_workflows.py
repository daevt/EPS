"""T157 — quickstart business workflows driven entirely through the HTTP API (V1, V7, V10,
V11, V14, V15). Users register and sign in with real TOTP codes; payments go through the real
adapters to the live simulated providers, whose callbacks return into EPS."""

import pytest
from fastapi.testclient import TestClient

from app.modules.auth import mfa
from app.modules.escrow.models import Escrow
from tests.e2e.flow import Actor, actor, current_reference, provider_act
from tests.factories import (
    current_code,
    force_state,
    make_admin,
    make_merchant_client,
    make_user,
)

pytestmark = pytest.mark.slow


def register_and_login(app, login_id: str, name: str) -> Actor:
    """U1 + U2 exactly as a person would: register, scan (secret), confirm, sign in."""
    c = TestClient(app)
    r = c.post("/api/v1/auth/register", json={"login_identifier": login_id, "display_name": name,
                                               "password": "Correct-Horse-9"})
    assert r.status_code == 201, r.text
    enrol = r.json()
    secret = enrol["otpauth_uri"].split("secret=")[1].split("&")[0]
    r = c.post("/api/v1/auth/register/verify-mfa",
               json={"enrollment_token": enrol["enrollment_token"], "code": current_code(secret)})
    assert r.json()["status"] == "ACTIVE"
    # TOTP replay protection blocks re-using this step's code: sign in with the next step's
    # code, which the ±1-step window accepts (exactly what a user waiting 30 s would type).
    next_code = mfa.code_for_step(secret, mfa.current_step() + 1)
    r = c.post("/api/v1/auth/login", json={"login_identifier": login_id,
                                           "password": "Correct-Horse-9"})
    r = c.post("/api/v1/auth/login/mfa", json={"challenge_token": r.json()["challenge_token"],
                                               "code": next_code})
    assert r.status_code == 200, r.text
    return Actor(c, c.cookies["eps_csrf"])


def _create(buyer: Actor, seller_login: str, amount=1_500_000, kind="GOODS") -> str:
    r = buyer.post("/escrows", json={"seller_login_identifier": seller_login,
                                     "transaction_type": kind, "amount_vnd": amount,
                                     "deliverable_description": "10 ceramic cups",
                                     "acceptance_criteria": "Intact, matching photos"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _accept_and_fund(buyer: Actor, seller: Actor, eid: str, control, provider="BANK"):
    assert seller.post(f"/escrows/{eid}/seller-response", json={"decision": "ACCEPT"}).json()[
        "state"] == "AWAITING_FUNDING"
    r = buyer.post(f"/escrows/{eid}/funding", json={"provider": provider, "terms_confirmed": True})
    assert r.json()["state"] == "FUNDING_PENDING"
    provider_act(control, current_reference(r.json()), "succeed")
    assert buyer.escrow(eid)["state"] == "HELD"


def test_v1_happy_path_to_released(app_instance, client, db_session, live_providers):
    buyer = register_and_login(app_instance, "v1.buyer@demo.local", "Bao Buyer")
    seller = register_and_login(app_instance, "v1.seller@demo.local", "Son Seller")
    seller_account = seller.get("/auth/me").json()["payout_destination"]
    assert seller_account.startswith("SIM-BANK-")
    eid = _create(buyer, "v1.seller@demo.local")
    assert buyer.escrow(eid)["state"] == "AWAITING_SELLER"
    _accept_and_fund(buyer, seller, eid, live_providers)
    assert seller.post(f"/escrows/{eid}/delivery", data={"explanation": "Handed over"}).json()[
        "state"] == "DELIVERED"
    r = buyer.post(f"/escrows/{eid}/release")
    assert r.json()["state"] == "RELEASE_PENDING"
    ref = current_reference(r.json())
    instruction = next(i for i in live_providers.get("/control/instructions").json()
                       if i["eps_reference"] == ref)
    assert (instruction["provider"], instruction["counterparty_ref"]) == ("BANK", seller_account)
    provider_act(live_providers, ref, "succeed")
    assert buyer.escrow(eid)["state"] == "RELEASED"
    assert seller.escrow(eid)["state"] == "RELEASED"


def test_v7_mutual_refund_to_original_gateway_source(app_instance, client, db_session,
                                                     live_providers):
    buyer = register_and_login(app_instance, "v7.buyer@demo.local", "Buyer")
    seller = register_and_login(app_instance, "v7.seller@demo.local", "Seller")
    eid = _create(buyer, "v7.seller@demo.local")
    _accept_and_fund(buyer, seller, eid, live_providers, provider="GATEWAY")
    pid = seller.post(f"/escrows/{eid}/refund-proposals",
                      json={"reason": "Out of stock"}).json()["id"]
    r = buyer.post(f"/escrows/{eid}/refund-proposals/{pid}/response", json={"decision": "ACCEPT"})
    assert r.json()["state"] == "REFUND_PENDING"
    ref = current_reference(r.json())
    funding = next(i for i in live_providers.get("/control/instructions").json()
                   if i["kind"] == "FUNDING" and i["provider"] == "GATEWAY"
                   and i["status"] == "SUCCEEDED" and i["amount_vnd"] == 1_500_000)
    refund = next(i for i in live_providers.get("/control/instructions").json()
                  if i["eps_reference"] == ref)
    assert refund["provider"] == "GATEWAY" and refund["counterparty_ref"].startswith("SIM-GW-TOK-")
    assert funding["provider"] == "GATEWAY"
    provider_act(live_providers, ref, "succeed")
    assert buyer.escrow(eid)["state"] == "REFUNDED"


def _held_dispute(app_instance, live_providers, tag):
    buyer = register_and_login(app_instance, f"{tag}.buyer@demo.local", "Buyer")
    seller = register_and_login(app_instance, f"{tag}.seller@demo.local", "Seller")
    eid = _create(buyer, f"{tag}.seller@demo.local")
    _accept_and_fund(buyer, seller, eid, live_providers)
    d = buyer.post(f"/escrows/{eid}/dispute", data={"reason": "Never arrived",
                                                    "explanation": "Tracking shows nothing"})
    assert d.status_code == 201, d.text
    return buyer, seller, eid, d.json()["id"]


def test_v10_stale_revision_then_decision(app_instance, client, db_session, live_providers):
    buyer, seller, eid, did = _held_dispute(app_instance, live_providers, "v10")
    admin = actor(app_instance, make_admin(db_session, permissions=("DISPUTE_RESOLVE",)))
    db_session.commit()
    n = admin.get(f"/admin/disputes/{did}").json()["dispute"]["evidence_revision"]
    seller.post(f"/disputes/{did}/evidence", data={"explanation": "Signed receipt"})
    r = admin.post(f"/admin/disputes/{did}/decision",
                   json={"outcome": "REFUND", "reason": "No delivery", "reviewed_revision": n})
    assert r.status_code == 409 and r.json()["code"] == "STALE_EVIDENCE_REVISION"
    fresh = admin.get(f"/admin/disputes/{did}").json()["dispute"]
    assert fresh["evidence_revision"] == n + 1
    r = admin.post(f"/admin/disputes/{did}/decision",
                   json={"outcome": "RELEASE", "reason": "Receipt is convincing",
                         "reviewed_revision": n + 1})
    assert r.status_code == 202 and r.json()["state"] == "RELEASE_PENDING"


def test_v11_failed_payout_then_retry(app_instance, client, db_session, live_providers):
    _, _, eid, did = _held_dispute(app_instance, live_providers, "v11")
    admin = actor(app_instance,
                  make_admin(db_session, permissions=("DISPUTE_RESOLVE", "RECONCILE")))
    db_session.commit()
    r = admin.post(f"/admin/disputes/{did}/decision",
                   json={"outcome": "RELEASE", "reason": "Delivered", "reviewed_revision": 1})
    first_ref = current_reference(r.json())
    provider_act(live_providers, first_ref, "fail")
    failed = next(a for a in admin.get("/admin/payment-attempts").json()
                  if a["reference"] == first_ref)
    assert failed["status"] == "FAILED"
    r = admin.post(f"/admin/payment-attempts/{failed['id']}/retry", json={"reason": "Bank glitch"})
    assert r.status_code == 202 and r.json()["retry_of"] == failed["id"]
    provider_act(live_providers, r.json()["reference"], "succeed")
    review = admin.get(f"/admin/disputes/{did}").json()
    assert review["escrow"]["state"] == "RELEASED"
    assert [a["status"] for a in review["attempts"]] == ["SUCCEEDED", "FAILED", "SUCCEEDED"]


def test_v14_merchant_isolation(app_instance, client, db_session):
    seller, buyer = make_user(db_session), make_user(db_session)
    own, own_secret = make_merchant_client(db_session, seller=seller.user)
    other, other_secret = make_merchant_client(db_session, seller=make_user(db_session).user)
    db_session.commit()
    m = TestClient(app_instance)
    r = m.post("/api/v1/merchant/escrows", auth=(own.client_id, own_secret),
               headers={"Idempotency-Key": "v14-order-0001"},
               json={"buyer_login_identifier": buyer.login, "transaction_type": "GOODS",
                     "amount_vnd": 500_000, "deliverable_description": "Lamp",
                     "acceptance_criteria": "Works"})
    assert r.status_code == 201
    ref = r.json()["reference"]
    assert m.get(f"/api/v1/merchant/escrows/{ref}", auth=(own.client_id, own_secret)).json()[
        "state"] == "AWAITING_SELLER"
    assert m.get(f"/api/v1/merchant/escrows/{ref}",
                 auth=(other.client_id, other_secret)).status_code == 404
    human = actor(app_instance, buyer).post("/escrows", json={
        "seller_login_identifier": seller.login, "transaction_type": "GOODS", "amount_vnd": 9,
        "deliverable_description": "x", "acceptance_criteria": "y"}).json()["reference"]
    assert m.get(f"/api/v1/merchant/escrows/{human}",
                 auth=(own.client_id, own_secret)).status_code == 404
    assert m.post("/api/v1/auth/login", json={"login_identifier": own.client_id,
                                              "password": own_secret}).status_code == 401


def test_v15_policy_snapshot(app_instance, client, db_session):
    buyer_user, seller_user = make_user(db_session), make_user(db_session)
    admin = actor(app_instance, make_admin(db_session, permissions=("POLICY_MANAGE",)))
    db_session.commit()
    buyer, seller = actor(app_instance, buyer_user), actor(app_instance, seller_user)
    old = _create(buyer, seller_user.login, amount=1000)
    r = admin.post("/admin/policy/versions", json={
        "base_version": 1, "goods_evidence_required": True, "services_evidence_required": True,
        "change_reason": "Require photos for goods"})
    assert r.status_code == 201 and r.json()["version"] == 2
    new = _create(buyer, seller_user.login, amount=2000)
    assert buyer.escrow(old)["policy_snapshot"] == {"version": 1, "evidence_required": False}
    assert buyer.escrow(new)["policy_snapshot"] == {"version": 2, "evidence_required": True}
    for eid in (old, new):
        force_state(db_session, db_session.get(Escrow, eid), "HELD")
    db_session.commit()
    assert seller.post(f"/escrows/{old}/delivery", data={"explanation": "text only"}).json()[
        "state"] == "DELIVERED"
    r = seller.post(f"/escrows/{new}/delivery", data={"explanation": "text only"})
    assert r.status_code == 422 and r.json()["code"] == "EVIDENCE_REQUIRED"
