"""T043 — Merchant client authentication is separate from human login (FR-005, U2-AC4)."""

import pytest
from fastapi import Depends

from app.core.principals import MerchantPrincipal
from app.modules.merchant.deps import current_merchant
from tests.factories import login, make_merchant_client, make_user

PROBE = "/api/v1/_probe/merchant"


@pytest.fixture
def probe(app_instance):
    def endpoint(p: MerchantPrincipal = Depends(current_merchant)):
        return {"client_id": p.client_id, "bound_seller_id": str(p.bound_seller_id)}

    app_instance.add_api_route(PROBE, endpoint, methods=["GET"])


@pytest.fixture
def merchant(db_session):
    seller = make_user(db_session)
    client_obj, secret = make_merchant_client(db_session, seller=seller.user)
    return client_obj, secret, seller


def test_valid_credentials(client, probe, merchant):
    m, secret, seller = merchant
    r = client.get(PROBE, auth=(m.client_id, secret))
    assert r.status_code == 200
    assert r.json() == {"client_id": m.client_id, "bound_seller_id": str(seller.id)}


@pytest.mark.parametrize("auth", [None, ("unknown", "x"), ("WRONG", "WRONG")])
def test_missing_or_invalid_credentials(client, probe, merchant, auth):
    m, secret, _ = merchant
    if auth == ("WRONG", "WRONG"):
        auth = (m.client_id, secret + "x")
    r = client.get(PROBE, auth=auth)
    assert r.status_code == 401
    assert r.json()["code"] == "MERCHANT_UNAUTHENTICATED"
    assert r.headers["www-authenticate"].startswith("Basic")


def test_disabled_client_rejected(client, probe, db_session):
    seller = make_user(db_session)
    m, secret = make_merchant_client(db_session, seller=seller.user, status="DISABLED")
    assert client.get(PROBE, auth=(m.client_id, secret)).status_code == 401


def test_human_session_cookie_not_accepted(client, probe, db_session):
    login(client, make_user(db_session))
    assert client.get(PROBE).status_code == 401


def test_merchant_credentials_rejected_by_human_login(client, merchant):
    m, secret, _ = merchant
    r = client.post("/api/v1/auth/login",
                    json={"login_identifier": m.client_id, "password": secret})
    assert r.status_code == 401


def test_openapi_declares_merchant_basic_scheme(client, probe):
    schemes = client.get("/api/v1/openapi.json").json()["components"]["securitySchemes"]
    assert schemes["merchantBasic"] == {
        "type": "http", "scheme": "basic",
        "description": "Merchant client_id / client_secret. Not accepted by human login.",
    }
