"""T127 — Merchant credential lifecycle via the operator CLI."""

import pytest
from sqlalchemy import select

from app.cli import CliError, disable_merchant, list_merchants, rotate_merchant_secret
from app.modules.audit.models import AuditLog
from tests.factories import make_merchant_client, make_user


@pytest.fixture
def merchant(db_session):
    seller = make_user(db_session, login="shop.seller@demo.local")
    return make_merchant_client(db_session, seller=seller.user)


def _status(client, merchant, secret):
    return client.get("/api/v1/merchant/escrows", auth=(merchant.client_id, secret)).status_code


def test_rotate_invalidates_old_secret_immediately(client, db_session, merchant):
    client_row, old_secret = merchant
    assert _status(client, client_row, old_secret) == 200
    out = rotate_merchant_secret(db_session, client_id=client_row.client_id)
    assert out["client_secret"] != old_secret
    assert _status(client, client_row, old_secret) == 401
    assert _status(client, client_row, out["client_secret"]) == 200
    event = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "MERCHANT_SECRET_ROTATED")).one()
    assert out["client_secret"] not in str(event.details)


def test_disable_rejects_all_requests_and_is_idempotent(client, db_session, merchant):
    client_row, secret = merchant
    assert disable_merchant(db_session, client_id=client_row.client_id)["status"] == "DISABLED"
    assert _status(client, client_row, secret) == 401
    disable_merchant(db_session, client_id=client_row.client_id)
    assert len(db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "MERCHANT_DISABLED")).all()) == 1
    with pytest.raises(CliError):
        rotate_merchant_secret(db_session, client_id=client_row.client_id)


def test_list_has_no_secrets(db_session, merchant):
    client_row, secret = merchant
    rows = list_merchants(db_session)
    assert rows == [{"client_id": client_row.client_id, "name": "Test Merchant",
                     "status": "ACTIVE", "bound_seller": "shop.seller@demo.local"}]
    assert secret not in str(rows) and client_row.secret_hash not in str(rows)


def test_unknown_client(db_session):
    with pytest.raises(CliError):
        rotate_merchant_secret(db_session, client_id="mc_nope")
    with pytest.raises(CliError):
        disable_merchant(db_session, client_id="mc_nope")


def test_main_dispatches_new_commands(committed_db, capsys):
    from app.cli import main, seed_merchant
    from app.db import get_sessionmaker

    with get_sessionmaker()() as s:
        seller = make_user(s, login="cli.seller@demo.local")
        s.commit()
        client_id = seed_merchant(s, name="CLI Shop", seller_login=seller.login)["client_id"]
    assert main(["list-merchants"]) == 0
    assert "CLI Shop" in capsys.readouterr().out
    assert main(["rotate-merchant-secret", "--client-id", client_id]) == 0
    assert "client_secret" in capsys.readouterr().out
    assert main(["disable-merchant", "--client-id", client_id]) == 0
    assert "DISABLED" in capsys.readouterr().out
    assert main(["disable-merchant", "--client-id", "mc_missing"]) == 2
