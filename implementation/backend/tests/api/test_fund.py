"""T083 — B3 Fund Escrow: B3-AC1…AC6 and U4-AC2 (pending shown with its PAY- reference)."""

import pytest
from sqlalchemy import func, select

from app.modules.payments.models import PaymentAttempt
from tests.factories import force_state, login, make_escrow, make_user


@pytest.fixture
def setup(db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller, state="AWAITING_FUNDING")
    return buyer, seller, escrow


def _fund(client, csrf, escrow, provider="BANK", confirmed=True, key="fund-key-0001"):
    return client.post(f"/api/v1/escrows/{escrow.id}/funding",
                       json={"provider": provider, "terms_confirmed": confirmed},
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


def _attempts(db_session, escrow):
    return db_session.scalar(select(func.count()).select_from(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id))


@pytest.mark.parametrize("provider", ["BANK", "GATEWAY"])
def test_fund_creates_one_attempt_and_is_pending(client, db_session, setup, fake_providers,
                                                 provider):
    buyer, _, escrow = setup
    r = _fund(client, login(client, buyer), escrow, provider)
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["state"] == "FUNDING_PENDING"
    assert body["payment_status"]["is_pending"] is True
    current = body["payment_status"]["current_attempt"]
    assert current["reference"].startswith("PAY-") and current["status"] == "PENDING"
    assert current["kind"] == "FUNDING" and current["provider"] == provider
    assert current["amount_vnd"] == escrow.amount_vnd
    assert body["allowed_actions"] == []  # no cancel, no second funding
    sent = fake_providers[provider].dispatched
    assert len(sent) == 1 and sent[0].eps_reference == current["reference"]
    if provider == "BANK":  # Buyer's simulated account is the debit source
        from app.modules.users import service as users

        assert sent[0].counterparty_ref == users.payout_destination(db_session,
                                                                    buyer.id).account_ref
    else:
        assert sent[0].counterparty_ref is None


def test_detail_shows_pending_after_dispatch_unknown(client, db_session, setup, fake_providers):
    buyer, _, escrow = setup
    fake_providers["BANK"].next_dispatch = "UNKNOWN"
    csrf = login(client, buyer)
    _fund(client, csrf, escrow)
    detail = client.get(f"/api/v1/escrows/{escrow.id}").json()
    assert detail["state"] == "FUNDING_PENDING"  # never HELD from the client side
    assert detail["payment_status"]["current_attempt"]["status"] == "UNKNOWN"
    assert detail["payment_status"]["is_pending"] is True


def test_seller_cannot_fund_and_stranger_gets_404(client, db_session, setup):
    _, seller, escrow = setup
    r = _fund(client, login(client, seller), escrow)
    assert r.status_code == 403 and r.json()["code"] == "NOT_BUYER"
    stranger = make_user(db_session)
    assert _fund(client, login(client, stranger), escrow).status_code == 404


@pytest.mark.parametrize("state,code", [("AWAITING_SELLER", "INVALID_STATE"),
                                        ("CANCELLED", "INVALID_STATE"),
                                        ("HELD", "INVALID_STATE")])
def test_wrong_states_rejected(client, db_session, setup, state, code):
    buyer, _, escrow = setup
    force_state(db_session, escrow, state)
    r = _fund(client, login(client, buyer), escrow)
    assert r.status_code == 409 and r.json()["code"] == code
    assert _attempts(db_session, escrow) == 0


def test_unresolved_attempt_blocks_second_funding(client, db_session, setup):
    buyer, _, escrow = setup
    csrf = login(client, buyer)
    _fund(client, csrf, escrow)
    r = _fund(client, csrf, escrow, key="fund-key-0002")
    assert r.status_code == 409 and r.json()["code"] == "ATTEMPT_ACTIVE"
    assert _attempts(db_session, escrow) == 1


def test_repeat_key_replays_without_second_dispatch(client, db_session, setup, fake_providers):
    buyer, _, escrow = setup
    csrf = login(client, buyer)
    first = _fund(client, csrf, escrow)
    again = _fund(client, csrf, escrow)
    assert again.status_code == 202 and again.headers["Idempotent-Replayed"] == "true"
    assert again.json() == first.json()
    assert _attempts(db_session, escrow) == 1
    assert len(fake_providers["BANK"].dispatched) == 1


@pytest.mark.parametrize("body", [
    {"provider": "BANK", "terms_confirmed": "yes"},
    {"provider": "PAYPAL", "terms_confirmed": True},
    {"provider": "BANK"},
    {"provider": "BANK", "terms_confirmed": True, "amount_vnd": 1},
])
def test_invalid_body_rejected(client, db_session, setup, body):
    buyer, _, escrow = setup
    r = client.post(f"/api/v1/escrows/{escrow.id}/funding", json=body,
                    headers={"X-CSRF-Token": login(client, buyer), "Idempotency-Key": "k-000001"})
    assert r.status_code == 422
    assert _attempts(db_session, escrow) == 0


def test_terms_must_be_confirmed(client, db_session, setup):
    buyer, _, escrow = setup
    r = _fund(client, login(client, buyer), escrow, confirmed=False)
    assert r.status_code == 422 and r.json()["code"] == "TERMS_NOT_CONFIRMED"


def test_client_cannot_set_held(client, db_session, setup):
    buyer, _, escrow = setup
    csrf = login(client, buyer)
    _fund(client, csrf, escrow)
    # There is no endpoint a client can use to mark funding successful.
    paths = {r.path for r in client.app.routes}
    assert not any("confirm" in p and "provider-callbacks" not in p for p in paths)
    db_session.refresh(escrow)
    assert escrow.state == "FUNDING_PENDING"
