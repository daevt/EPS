"""T047 — every escrow CHECK constraint and the immutability triggers reject violations."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.modules.escrow.models import Escrow
from tests.factories import make_escrow, make_user


@pytest.fixture
def parties(db_session):
    return make_user(db_session), make_user(db_session)


def _escrow(buyer, seller, **overrides) -> Escrow:
    values = dict(id=uuid.uuid4(), reference=f"ESC-T-{uuid.uuid4().hex[:8]}",
                  buyer_id=buyer.id, seller_id=seller.id, created_via="USER",
                  transaction_type="GOODS", amount_vnd=1000, currency="VND",
                  state="AWAITING_SELLER", seller_destination_ref="SIM-BANK-000000000001")
    values.update(overrides)
    return Escrow(**values)


@pytest.mark.parametrize("overrides", [
    {"amount_vnd": 0},
    {"amount_vnd": -5},
    {"currency": "USD"},
    {"state": "DISPUTED"},
    {"transaction_type": "CRYPTO"},
    {"created_via": "MERCHANT"},                       # merchant without owner
    {"state": "HELD"},                                 # funded state without source
    {"state": "CANCELLED"},                            # cancelled without reason
    {"funding_provider": "PAYPAL"},
    {"cancelled_by": "ADMIN"},
])
def test_check_constraints_reject(db_session, parties, overrides):
    buyer, seller = parties
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(_escrow(buyer, seller, **overrides))
        db_session.flush()


def test_buyer_must_differ_from_seller(db_session, parties):
    buyer, _ = parties
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(_escrow(buyer, buyer))
        db_session.flush()


def test_funded_state_with_source_is_accepted(db_session, parties):
    buyer, seller = parties
    db_session.add(_escrow(buyer, seller, state="HELD", funding_provider="BANK",
                           funding_source_ref="SIM-BANK-000000000002"))
    db_session.flush()


@pytest.mark.parametrize("statement", [
    "UPDATE escrow_terms SET deliverable_description = 'changed'",
    "UPDATE escrow_terms SET acceptance_criteria = 'changed'",
    "DELETE FROM escrow_terms",
])
def test_terms_text_is_immutable(db_session, statement):
    make_escrow(db_session)
    with pytest.raises(DBAPIError, match="immutable|cannot be deleted"), db_session.begin_nested():
        db_session.execute(text(statement))


def test_terms_lock_only_once(db_session):
    make_escrow(db_session)
    db_session.execute(text("UPDATE escrow_terms SET locked_at = now()"))
    with pytest.raises(DBAPIError), db_session.begin_nested():
        db_session.execute(text("UPDATE escrow_terms SET locked_at = now() + interval '1 day'"))


@pytest.mark.parametrize("statement", [
    "UPDATE policy_snapshots SET goods_evidence_required = true",
    "DELETE FROM policy_snapshots",
    "UPDATE policy_versions SET services_evidence_required = false",
])
def test_policy_rows_are_immutable(db_session, statement):
    make_escrow(db_session)
    with pytest.raises(DBAPIError, match="immutable"), db_session.begin_nested():
        db_session.execute(text(statement))


def test_audit_and_notification_reference_real_escrows(db_session):
    from app.modules.audit import service as audit

    with pytest.raises(IntegrityError), db_session.begin_nested():
        audit.record(db_session, actor_type="SYSTEM", event_type="X", escrow_id=uuid.uuid4())
