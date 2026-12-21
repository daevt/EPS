"""T033 — resource ownership: non-participants get 404 and an ACCESS_DENIED audit row."""

import uuid

import pytest
from sqlalchemy import select

from app.core.authorization import assert_escrow_visible, is_visible, party_role
from app.core.errors import NotFound
from app.core.principals import HumanPrincipal, MerchantPrincipal
from app.modules.audit.models import AuditLog
from tests.factories import make_escrow, make_merchant_client, make_user


def _human(user_id, role="USER"):
    return HumanPrincipal(user_id=user_id, role=role, login_identifier="x", display_name="x",
                          session_id=uuid.uuid4())


@pytest.fixture
def escrow(db_session):
    seller = make_user(db_session)
    merchant, _ = make_merchant_client(db_session, seller=seller.user)
    return make_escrow(db_session, seller=seller, merchant_client=merchant)


def test_party_role(escrow):
    assert party_role(escrow, escrow.buyer_id) == "BUYER"
    assert party_role(escrow, escrow.seller_id) == "SELLER"
    assert party_role(escrow, uuid.uuid4()) is None


def test_participants_and_owner_are_visible(db_session, escrow):
    assert_escrow_visible(db_session, escrow, _human(escrow.buyer_id), "view")
    assert_escrow_visible(db_session, escrow, _human(escrow.seller_id), "view")
    owner = MerchantPrincipal(escrow.merchant_client_id, "mc", escrow.seller_id)
    assert_escrow_visible(db_session, escrow, owner, "view")


def test_admin_is_not_a_participant(escrow):
    assert not is_visible(escrow, _human(escrow.buyer_id, role="ADMIN"))


@pytest.mark.parametrize("principal_kind", ["stranger", "other_merchant"])
def test_non_participant_gets_not_found_and_audit(db_session, escrow, principal_kind):
    before = len(db_session.scalars(
        select(AuditLog).where(AuditLog.event_type == "ACCESS_DENIED")).all())
    principal = (_human(uuid.uuid4()) if principal_kind == "stranger"
                 else MerchantPrincipal(uuid.uuid4(), "mc_other", uuid.uuid4()))
    with pytest.raises(NotFound):
        assert_escrow_visible(db_session, escrow, principal, "escrow.view")
    rows = db_session.scalars(select(AuditLog).where(AuditLog.event_type == "ACCESS_DENIED")
                              .order_by(AuditLog.id)).all()
    assert len(rows) == before + 1
    row = rows[-1]
    assert row.escrow_id == escrow.id
    assert row.entity_id == str(escrow.id)
    assert row.details == {"operation": "escrow.view"}
    assert row.actor_type == ("USER" if principal_kind == "stranger" else "MERCHANT")
