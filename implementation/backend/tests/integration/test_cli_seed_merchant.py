"""T039 — seed-merchant: bound Seller must be an ACTIVE ordinary account; secret hashed."""

import pytest
from sqlalchemy import select

from app.cli import CliError, seed_admin, seed_merchant
from app.core import security
from app.modules.merchant.models import MerchantClient
from tests.factories import make_user


def test_seed_merchant_binds_seller_and_hashes_secret(db_session):
    seller = make_user(db_session)
    out = seed_merchant(db_session, name="Demo Marketplace", seller_login=seller.login)
    client = db_session.scalars(select(MerchantClient)).one()
    assert client.client_id == out["client_id"] and client.bound_seller_id == seller.id
    assert client.status == "ACTIVE"
    assert out["client_secret"] not in client.secret_hash
    assert security.verify_secret(client.secret_hash, out["client_secret"])


@pytest.mark.parametrize("kind", ["admin", "inactive", "unknown"])
def test_rejects_invalid_seller(db_session, kind):
    if kind == "admin":
        login = seed_admin(db_session, login="a@eps.local", name="A")["login"]
    elif kind == "inactive":
        login = make_user(db_session, status="PENDING_MFA_ENROLLMENT").login
    else:
        login = "ghost@example.test"
    with pytest.raises(CliError):
        seed_merchant(db_session, name="M", seller_login=login)
