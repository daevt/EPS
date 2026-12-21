"""T051/T053 — service-level guards that the HTTP schema cannot reach (used by B1.API)."""

import uuid

import pytest

from app.core.errors import ValidationFailed
from app.core.principals import HumanPrincipal
from app.modules.escrow import service
from tests.factories import make_escrow, make_user


def _create(db_session, buyer, seller_login, **overrides):
    kwargs = dict(buyer_id=buyer.id, seller_login=seller_login, transaction_type="GOODS",
                  amount_vnd=1000, deliverable_description="d", acceptance_criteria="c")
    kwargs.update(overrides)
    return service.create_escrow(db_session, **kwargs)


@pytest.mark.parametrize("overrides,code", [
    ({"transaction_type": "CRYPTO"}, "INVALID_TRANSACTION_TYPE"),
    ({"amount_vnd": 0}, "INVALID_AMOUNT"),
    ({"amount_vnd": 10.0}, "INVALID_AMOUNT"),
    ({"amount_vnd": True}, "INVALID_AMOUNT"),
    ({"deliverable_description": "  "}, "INVALID_TERMS"),
])
def test_service_rejects_invalid_terms(db_session, overrides, code):
    buyer, seller = make_user(db_session), make_user(db_session)
    with pytest.raises(ValidationFailed) as exc:
        _create(db_session, buyer, seller.login, **overrides)
    assert exc.value.code == code


def test_inactive_buyer_rejected(db_session):
    buyer = make_user(db_session, status="DISABLED")
    seller = make_user(db_session)
    with pytest.raises(ValidationFailed) as exc:
        _create(db_session, buyer, seller.login)
    assert exc.value.code == "UNKNOWN_BUYER"


def test_cancel_requires_reason_at_service_level(db_session):
    buyer = make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer)
    principal = HumanPrincipal(user_id=buyer.id, role="USER", login_identifier=buyer.login,
                               display_name="b", session_id=uuid.uuid4())
    with pytest.raises(ValidationFailed):
        service.cancel(db_session, escrow.id, principal, "   ")
