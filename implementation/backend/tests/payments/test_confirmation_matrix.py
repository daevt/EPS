"""T081 — PaymentConfirmationService outcome matrix (P1-AC1…AC9, payout equivalents,
analysis H1/H2/C1). Results are built directly; adapters are the in-memory fakes."""

import dataclasses
import uuid

import pytest
from sqlalchemy import select

from app.modules.audit.models import AuditLog
from app.modules.escrow import repository as escrow_repository
from app.modules.payments import confirmation, sweeper
from app.modules.payments import repository as payments_repository
from app.modules.payments import service as payments
from app.modules.payments.models import ProviderMessage, ReconciliationFlag
from tests.factories import force_state, make_escrow, make_user, result_for, start_funding


@pytest.fixture
def funding(db_session):
    """A Bank-funded escrow with one PENDING funding attempt (via real B3)."""
    buyer = make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, state="AWAITING_FUNDING")
    attempt = start_funding(db_session, escrow, buyer, "BANK")
    return escrow, attempt, buyer


def _refresh(db_session, *objs):
    for o in objs:
        db_session.refresh(o)


def _flags(db_session, **filters):
    stmt = select(ReconciliationFlag)
    for k, v in filters.items():
        stmt = stmt.where(getattr(ReconciliationFlag, k) == v)
    return db_session.scalars(stmt).all()


# ----------------------------------------------------------------------------- success / failure

def test_success_holds_funds_once_and_retains_source(db_session, funding):
    escrow, attempt, _ = funding
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "APPLIED"
    _refresh(db_session, escrow, attempt)
    assert (attempt.status, escrow.state) == ("SUCCEEDED", "HELD")
    assert escrow.funding_provider == "BANK"
    assert escrow.funding_source_ref == attempt.counterparty_ref == attempt.confirmed_source_ref
    assert escrow.held_at is not None and attempt.finalized_at is not None
    events = db_session.scalars(select(AuditLog.event_type).where(
        AuditLog.escrow_id == escrow.id)).all()
    assert "FUNDING_CONFIRMED" in events and "PROVIDER_MESSAGE_RECEIVED" in events


def test_gateway_success_uses_provider_token_as_source(db_session):
    buyer = make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, state="AWAITING_FUNDING")
    attempt = start_funding(db_session, escrow, buyer, "GATEWAY")
    assert attempt.counterparty_ref is None
    confirmation.apply(db_session, result_for(attempt, "SUCCEEDED",
                                              source_ref="SIM-GW-TOK-aaaabbbbccccdddd"))
    _refresh(db_session, escrow)
    assert (escrow.funding_provider, escrow.funding_source_ref) == (
        "GATEWAY", "SIM-GW-TOK-aaaabbbbccccdddd")


def test_confirmed_failure_returns_to_awaiting_funding(db_session, funding):
    escrow, attempt, _ = funding
    assert confirmation.apply(db_session, result_for(attempt, "FAILED")) == "APPLIED"
    _refresh(db_session, escrow, attempt)
    assert (attempt.status, escrow.state) == ("FAILED", "AWAITING_FUNDING")
    assert attempt.failure_code == "SIMULATED"
    assert not payments.has_active_attempt(db_session, escrow.id)


def test_pending_result_is_non_final(db_session, funding):
    escrow, attempt, _ = funding
    assert confirmation.apply(db_session, result_for(attempt, "PENDING")) == "NON_FINAL"
    _refresh(db_session, escrow, attempt)
    assert (attempt.status, escrow.state) == ("PENDING", "FUNDING_PENDING")
    assert attempt.last_result_at is not None


def test_unknown_then_late_success_applies_once(db_session, funding, fake_providers):
    escrow, attempt, _ = funding
    fake_providers["BANK"].next_dispatch = "UNKNOWN"
    payments.dispatch_after_commit(db_session, attempt.id)
    _refresh(db_session, attempt)
    assert attempt.status == "UNKNOWN"
    late = result_for(attempt, "SUCCEEDED")
    assert confirmation.apply(db_session, late) == "APPLIED"
    assert confirmation.apply(db_session, late) == "DUPLICATE"
    _refresh(db_session, escrow)
    assert escrow.state == "HELD"


# ----------------------------------------------------------------------------- duplicates / stale

def test_duplicate_same_message_id(db_session, funding):
    escrow, attempt, _ = funding
    r = result_for(attempt, "SUCCEEDED", message_id="msg-1")
    assert confirmation.apply(db_session, r) == "APPLIED"
    assert confirmation.apply(db_session, r) == "DUPLICATE"
    assert len(db_session.scalars(select(ProviderMessage).where(
        ProviderMessage.provider_message_id == "msg-1")).all()) == 1


def test_duplicate_new_message_id_same_result(db_session, funding):
    escrow, attempt, _ = funding
    confirmation.apply(db_session, result_for(attempt, "SUCCEEDED"))
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "DUPLICATE"
    _refresh(db_session, escrow)
    assert escrow.state == "HELD" and escrow.state_version == 3  # B1 + B3 + P1 only


def test_stale_non_final_after_success_is_ignored(db_session, funding):
    escrow, attempt, _ = funding
    confirmation.apply(db_session, result_for(attempt, "SUCCEEDED"))
    assert confirmation.apply(db_session, result_for(attempt, "PENDING")) == "STALE_IGNORED"
    _refresh(db_session, attempt)
    assert attempt.status == "SUCCEEDED"


# ------------------------------------------------------------------ mismatch / contradiction

@pytest.mark.parametrize("override", [
    {"amount_vnd": 1}, {"currency": "USD"}, {"kind": "REFUND"},
    {"counterparty_ref": "SIM-BANK-999999999999"}, {"source_ref": "SIM-BANK-999999999999"},
    {"source_ref": None}, {"provider_ref": "BANK-OTHER"}, {"status_override": None},
])
def test_mismatch_is_quarantined_and_flagged(db_session, funding, override):
    escrow, attempt, _ = funding
    attempt.provider_ref = f"FAKE-{attempt.reference}"
    db_session.flush()
    if "status_override" in override:
        r = dataclasses.replace(result_for(attempt, "SUCCEEDED"), status=None)
    else:
        r = result_for(attempt, "SUCCEEDED", **override)
    assert confirmation.apply(db_session, r) == "MISMATCH"
    _refresh(db_session, escrow, attempt)
    assert (attempt.status, escrow.state) == ("PENDING", "FUNDING_PENDING")
    flag = _flags(db_session, payment_attempt_id=attempt.id)[0]
    assert (flag.reason, flag.status) == ("MISMATCH", "OPEN")


def test_matching_result_closes_open_mismatch_flag(db_session, funding):
    escrow, attempt, _ = funding
    confirmation.apply(db_session, result_for(attempt, "SUCCEEDED", amount_vnd=1))
    confirmation.apply(db_session, result_for(attempt, "SUCCEEDED"))
    flag = _flags(db_session, payment_attempt_id=attempt.id)[0]
    assert flag.status == "CLOSED" and flag.closed_by_message_id is not None


def test_provider_mismatch_on_known_attempt(db_session, funding):
    _, attempt, _ = funding
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED",
                                                     provider="GATEWAY")) == "MISMATCH"


def test_contradiction_after_failure_is_flagged_never_applied(db_session, funding):
    escrow, attempt, _ = funding
    confirmation.apply(db_session, result_for(attempt, "FAILED"))
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "CONTRADICTION"
    _refresh(db_session, escrow, attempt)
    assert (attempt.status, escrow.state, escrow.funding_source_ref) == (
        "FAILED", "AWAITING_FUNDING", None)
    assert _flags(db_session, reason="CONTRADICTION")[0].status == "OPEN"


def test_contradiction_after_cancellation_never_credits(db_session, funding):
    escrow, attempt, buyer = funding
    confirmation.apply(db_session, result_for(attempt, "FAILED"))
    from app.modules.escrow import service as escrow_service
    from tests.factories import principal_for

    escrow_service.cancel(db_session, escrow.id, principal_for(buyer), "gave up")
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "CONTRADICTION"
    _refresh(db_session, escrow)
    assert escrow.state == "CANCELLED" and escrow.funding_source_ref is None


# ----------------------------------------------------------------------------- authentication

def test_unauthenticated_messages_are_grouped_and_never_applied(db_session, funding):
    escrow, attempt, _ = funding
    for _ in range(3):
        assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED", valid=False)) == \
            "UNAUTHENTICATED"
    _refresh(db_session, escrow)
    assert escrow.state == "FUNDING_PENDING"
    flags = _flags(db_session, reason="UNAUTHENTICATED")
    assert len(flags) == 1 and flags[0].occurrence_count == 3
    msgs = db_session.scalars(select(ProviderMessage).where(
        ProviderMessage.outcome == "UNAUTHENTICATED")).all()
    assert len(msgs) == 3 and all(m.provider_message_id is None for m in msgs)


def test_forged_message_cannot_block_genuine_message_id(db_session, funding):  # analysis H1
    escrow, attempt, _ = funding
    forged = result_for(attempt, "FAILED", valid=False, message_id="future-genuine-id")
    assert confirmation.apply(db_session, forged) == "UNAUTHENTICATED"
    genuine = result_for(attempt, "SUCCEEDED", message_id="future-genuine-id")
    assert confirmation.apply(db_session, genuine) == "APPLIED"
    _refresh(db_session, escrow)
    assert escrow.state == "HELD"


def test_unknown_reference_is_flagged(db_session, funding):
    _, attempt, _ = funding
    stray = result_for(attempt, "SUCCEEDED", eps_reference="PAY-DOES-NOT-EXIST")
    assert confirmation.apply(db_session, stray) == "UNKNOWN_ATTEMPT"
    assert _flags(db_session, reason="UNKNOWN_ATTEMPT")[0].payment_attempt_id is None


# ----------------------------------------------------------------------------- NOT_FOUND (FR-032)

def test_not_found_on_young_attempt_is_non_final(db_session, frozen_clock, funding):
    escrow, attempt, _ = funding
    r = result_for(attempt, "NOT_FOUND", channel="STATUS_QUERY")
    assert confirmation.apply(db_session, r) == "NON_FINAL"
    _refresh(db_session, attempt)
    assert attempt.status == "PENDING"


def test_not_found_after_timeout_plus_grace_is_confirmed_failure(db_session, frozen_clock):
    buyer = make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, state="AWAITING_FUNDING")
    attempt = start_funding(db_session, escrow, buyer, "BANK")
    frozen_clock.advance(seconds=36)  # > 5 s timeout + 30 s grace
    r = result_for(attempt, "NOT_FOUND", channel="STATUS_QUERY")
    assert confirmation.apply(db_session, r) == "APPLIED"
    _refresh(db_session, escrow, attempt)
    assert (attempt.status, attempt.failure_code, escrow.state) == (
        "FAILED", "NOT_FOUND", "AWAITING_FUNDING")


def test_not_found_via_callback_is_a_mismatch(db_session, funding):
    _, attempt, _ = funding
    assert confirmation.apply(db_session, result_for(attempt, "NOT_FOUND")) == "MISMATCH"


# ----------------------------------------------------------------------------- payouts

def test_payout_failure_keeps_direction_locked(db_session):
    escrow = make_escrow(db_session)
    force_state(db_session, escrow, "DELIVERED")
    attempt = payments.reserve_release(db_session, escrow, trigger="B4", actor_type="USER",
                                       actor_id=escrow.buyer_id)
    force_state(db_session, escrow, "RELEASE_PENDING")
    assert confirmation.apply(db_session, result_for(attempt, "FAILED")) == "APPLIED"
    _refresh(db_session, escrow, attempt)
    assert (attempt.status, escrow.state) == ("FAILED", "RELEASE_PENDING")
    assert "PAYOUT_FAILED" in db_session.scalars(select(AuditLog.event_type)).all()


def test_result_for_escrow_not_awaiting_it_is_a_contradiction(db_session):
    escrow = make_escrow(db_session)
    force_state(db_session, escrow, "DELIVERED")
    attempt = payments.reserve_release(db_session, escrow, trigger="B4", actor_type="USER",
                                       actor_id=escrow.buyer_id)
    # escrow deliberately NOT moved to RELEASE_PENDING
    assert confirmation.apply(db_session, result_for(attempt, "SUCCEEDED")) == "CONTRADICTION"
    _refresh(db_session, attempt)
    assert attempt.status == "PENDING"


# ----------------------------------------------------------------------------- dispatch & sweeper

def test_dispatch_accepted_records_provider_ref(db_session, funding, fake_providers):
    _, attempt, _ = funding
    outcome = payments.dispatch_after_commit(db_session, attempt.id)
    _refresh(db_session, attempt)
    assert outcome.status == "ACCEPTED"
    assert attempt.provider_ref == f"FAKE-{attempt.reference}" and attempt.dispatched_at
    instruction = fake_providers["BANK"].dispatched[0]
    assert instruction.callback_url == "http://testserver/api/v1/provider-callbacks/bank"
    assert instruction.amount_vnd == attempt.amount_vnd


def test_dispatch_never_overwrites_early_final_result(db_session, funding, fake_providers):
    escrow, attempt, _ = funding
    confirmation.apply(db_session, result_for(attempt, "SUCCEEDED"))
    fake_providers["BANK"].next_dispatch = "UNKNOWN"
    assert payments.dispatch_after_commit(db_session, attempt.id) is None
    _refresh(db_session, attempt)
    assert attempt.status == "SUCCEEDED"


def test_sweeper_marks_old_pending_unknown_only(db_session, frozen_clock):
    buyer = make_user(db_session)
    old_escrow = make_escrow(db_session, buyer=buyer, state="AWAITING_FUNDING")
    old = start_funding(db_session, old_escrow, buyer)
    done_escrow = make_escrow(db_session, buyer=buyer, state="AWAITING_FUNDING")
    done = start_funding(db_session, done_escrow, buyer)
    confirmation.apply(db_session, result_for(done, "SUCCEEDED"))
    frozen_clock.advance(seconds=121)
    young_escrow = make_escrow(db_session, buyer=buyer, state="AWAITING_FUNDING")
    young = start_funding(db_session, young_escrow, buyer)

    assert sweeper.run_once(db_session) == 1
    for a in (old, done, young):
        db_session.refresh(a)
    assert (old.status, done.status, young.status) == ("UNKNOWN", "SUCCEEDED", "PENDING")
    _refresh(db_session, old_escrow)
    assert old_escrow.state == "FUNDING_PENDING"  # escrow untouched
    assert sweeper.run_once(db_session) == 0      # idempotent
    # a late success after the sweeper still applies (UNKNOWN is not final)
    assert confirmation.apply(db_session, result_for(old, "SUCCEEDED")) == "APPLIED"


def test_attempt_reference_and_summary(db_session, funding):
    escrow, attempt, _ = funding
    assert attempt.reference.startswith("PAY-")
    summary = payments.summary_for_escrow(db_session, escrow.id, escrow.reference)
    assert summary["is_pending"] is True
    assert summary["current_attempt"]["reference"] == attempt.reference
    assert payments_repository.by_reference(db_session, attempt.reference).id == attempt.id
    assert escrow_repository.get(db_session, escrow.id).state == "FUNDING_PENDING"
    assert uuid.UUID(str(attempt.id))
