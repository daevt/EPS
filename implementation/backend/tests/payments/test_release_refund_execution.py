"""T086 — P2/P3 execution and confirmation before the user-facing triggers exist
(P2-AC1…AC7, P3-AC1…AC4). Escrows are placed in DELIVERED/HELD by the test factory; the
transition is applied with the real state machine."""

import pytest
from sqlalchemy import func, select

from app.core.errors import Conflict
from app.modules.escrow import state_machine
from app.modules.payments import confirmation
from app.modules.payments import service as payments
from app.modules.payments.models import PaymentAttempt
from app.modules.users import service as users
from tests.factories import force_state, make_escrow, result_for


def _reserve(db_session, escrow, kind, trigger):
    fn = payments.reserve_release if kind == "RELEASE" else payments.reserve_refund
    attempt = fn(db_session, escrow, trigger=trigger, actor_type="USER",
                 actor_id=escrow.buyer_id)
    state_machine.apply(db_session, escrow, trigger if trigger != "U8" else "U8_ACCEPT",
                        actor_type="USER", actor_id=escrow.buyer_id)
    db_session.flush()
    return attempt


@pytest.fixture
def delivered(db_session):
    escrow = make_escrow(db_session)
    force_state(db_session, escrow, "DELIVERED")
    return escrow


def test_release_goes_to_bank_and_fixed_seller_destination(db_session, delivered,
                                                           fake_providers):
    attempt = _reserve(db_session, delivered, "RELEASE", "B4")
    assert (attempt.kind, attempt.provider, attempt.counterparty_ref) == (
        "RELEASE", "BANK", delivered.seller_destination_ref)
    assert delivered.state == "RELEASE_PENDING"
    payments.dispatch_after_commit(db_session, attempt.id)
    assert fake_providers["BANK"].dispatched[0].counterparty_ref == \
        delivered.seller_destination_ref
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "APPLIED"
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "DUPLICATE"
    db_session.refresh(delivered)
    assert delivered.state == "RELEASED" and delivered.closed_at is not None


def test_release_never_via_gateway_even_if_gateway_funded(db_session):
    escrow = make_escrow(db_session, funding_provider="GATEWAY")
    force_state(db_session, escrow, "DELIVERED", funding_provider="GATEWAY")
    attempt = _reserve(db_session, escrow, "RELEASE", "B4")
    assert attempt.provider == "BANK"


def test_failed_release_keeps_reservation_locked(db_session, delivered):
    attempt = _reserve(db_session, delivered, "RELEASE", "B4")
    confirmation.apply(db_session, result_for(attempt, "FAILED"))
    db_session.refresh(delivered)
    assert delivered.state == "RELEASE_PENDING"
    assert state_machine.is_payout_reserved(delivered)
    # opposite payout cannot be started from RELEASE_PENDING
    with pytest.raises(Conflict):
        state_machine.apply(db_session, delivered, "U8_ACCEPT", actor_type="USER")
    with pytest.raises(Conflict):
        state_machine.apply(db_session, delivered, "A1_REFUND", actor_type="ADMIN")


def test_unknown_release_stays_pending_and_blocks_new_instruction(db_session, delivered,
                                                                  fake_providers):
    attempt = _reserve(db_session, delivered, "RELEASE", "B4")
    fake_providers["BANK"].next_dispatch = "UNKNOWN"
    payments.dispatch_after_commit(db_session, attempt.id)
    db_session.refresh(attempt)
    assert attempt.status == "UNKNOWN" and delivered.state == "RELEASE_PENDING"
    with pytest.raises(Conflict) as exc:
        payments.reserve_release(db_session, delivered, trigger="B4", actor_type="USER",
                                 actor_id=delivered.buyer_id)
    assert exc.value.code == "ATTEMPT_ACTIVE"


@pytest.mark.parametrize("funding_provider", ["BANK", "GATEWAY"])
def test_refund_returns_to_original_provider_and_source(db_session, funding_provider,
                                                        fake_providers):
    escrow = make_escrow(db_session, funding_provider=funding_provider)
    force_state(db_session, escrow, "HELD", funding_provider=funding_provider)
    attempt = _reserve(db_session, escrow, "REFUND", "U8")
    assert (attempt.provider, attempt.counterparty_ref) == (funding_provider,
                                                            escrow.funding_source_ref)
    if funding_provider == "BANK":
        assert escrow.funding_source_ref == users.payout_destination(
            db_session, escrow.buyer_id).account_ref
    payments.dispatch_after_commit(db_session, attempt.id)
    assert fake_providers[funding_provider].dispatched[0].counterparty_ref == \
        escrow.funding_source_ref
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "APPLIED"
    db_session.refresh(escrow)
    assert escrow.state == "REFUNDED"


def test_refund_to_a_different_source_is_rejected_as_mismatch(db_session):
    escrow = make_escrow(db_session)
    force_state(db_session, escrow, "HELD")
    attempt = _reserve(db_session, escrow, "REFUND", "U8")
    r = result_for(attempt, "SUCCEEDED", counterparty_ref="SIM-BANK-111111111111")
    assert confirmation.apply(db_session, r) == "MISMATCH"
    db_session.refresh(escrow)
    assert escrow.state == "REFUND_PENDING"


def test_refund_requires_confirmed_funding_source(db_session):
    escrow = make_escrow(db_session)
    with pytest.raises(Conflict) as exc:
        payments.reserve_refund(db_session, escrow, trigger="U8", actor_type="USER",
                                actor_id=escrow.buyer_id)
    assert exc.value.code == "NO_FUNDING_SOURCE"


def test_at_most_one_successful_payout(db_session, delivered):
    attempt = _reserve(db_session, delivered, "RELEASE", "B4")
    confirmation.apply(db_session, result_for(attempt, "SUCCEEDED"))
    assert db_session.scalar(select(func.count()).select_from(PaymentAttempt).where(
        PaymentAttempt.escrow_id == delivered.id, PaymentAttempt.status == "SUCCEEDED")) == 1
