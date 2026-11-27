"""T054/T080/T100 — allowed_actions mirror the service guards (same predicates)."""

from types import SimpleNamespace

import pytest

from app.modules.escrow import actions
from app.modules.escrow.models import STATES

CTX = actions.ActionContext()
DELIVERED_OK = actions.ActionContext(has_delivery=True, evidence_ok=True)


def _e(state):
    return SimpleNamespace(state=state)


def _expected(state, role, ctx):
    exp = []
    if role == "SELLER" and state == "AWAITING_SELLER":
        exp += ["ACCEPT_TERMS", "REJECT_TERMS"]
    if role == "BUYER" and state in ("AWAITING_SELLER", "AWAITING_FUNDING"):
        exp.append("CANCEL")
    if role == "BUYER" and state == "AWAITING_FUNDING" and not ctx.has_active_attempt:
        exp.append("FUND")
    unblocked = (state not in ("RELEASE_PENDING", "REFUND_PENDING")
                 and not ctx.has_open_dispute and ctx.pending_proposal_by is None)
    if role == "SELLER" and state == "HELD" and unblocked:
        exp.append("RECORD_DELIVERY")
    if role == "BUYER" and state == "DELIVERED" and ctx.evidence_ok and unblocked:
        exp.append("CONFIRM_RELEASE")
    if state in ("HELD", "DELIVERED") and unblocked:
        exp.append("PROPOSE_REFUND")
    if ctx.pending_proposal_by == role:
        exp.append("WITHDRAW_REFUND")
    if (ctx.pending_proposal_by not in (None, role) and state in ("HELD", "DELIVERED")
            and not ctx.has_open_dispute):
        exp.append("RESPOND_REFUND")
    if (state in ("HELD", "DELIVERED") and not ctx.dispute_ever_opened):
        exp.append("OPEN_DISPUTE")
    if ctx.has_open_dispute:
        exp.append("SUBMIT_EVIDENCE")
    return exp


CONTEXTS = [
    CTX,
    DELIVERED_OK,
    actions.ActionContext(has_active_attempt=True),
    actions.ActionContext(pending_proposal_by="BUYER", has_delivery=True),
    actions.ActionContext(pending_proposal_by="SELLER", has_delivery=True),
    actions.ActionContext(has_delivery=True, evidence_ok=False),
    actions.ActionContext(has_open_dispute=True, dispute_ever_opened=True, has_delivery=True),
    actions.ActionContext(dispute_ever_opened=True, has_delivery=True),  # RESOLVED dispute
]


@pytest.mark.parametrize("ctx", CONTEXTS)
@pytest.mark.parametrize("role", ["BUYER", "SELLER"])
@pytest.mark.parametrize("state", STATES)
def test_actions_match_rules(state, role, ctx):
    assert actions.allowed_actions(_e(state), role, ctx) == _expected(state, role, ctx)


def test_non_participant_has_no_actions():
    for state in STATES:
        for ctx in CONTEXTS:
            assert actions.allowed_actions(_e(state), None, ctx) == []


def test_funding_unavailable_before_seller_acceptance():  # B1-AC7
    assert "FUND" not in actions.allowed_actions(_e("AWAITING_SELLER"), "BUYER", CTX)


def test_t080_no_fund_or_cancel_while_funding_pending_and_both_after_failure():
    pending = actions.allowed_actions(_e("FUNDING_PENDING"), "BUYER",
                                      actions.ActionContext(has_active_attempt=True))
    assert pending == []
    assert actions.allowed_actions(_e("AWAITING_FUNDING"), "BUYER", CTX) == ["CANCEL", "FUND"]


def test_pending_proposal_blocks_delivery_and_release():  # FR-042
    by_buyer = actions.ActionContext(pending_proposal_by="BUYER", has_delivery=True)
    assert "RECORD_DELIVERY" not in actions.allowed_actions(_e("HELD"), "SELLER", by_buyer)
    assert "CONFIRM_RELEASE" not in actions.allowed_actions(_e("DELIVERED"), "BUYER", by_buyer)
    assert actions.allowed_actions(_e("DELIVERED"), "BUYER", by_buyer) == [
        "WITHDRAW_REFUND", "OPEN_DISPUTE"]
    assert actions.allowed_actions(_e("DELIVERED"), "SELLER", by_buyer) == [
        "RESPOND_REFUND", "OPEN_DISPUTE"]


def test_open_dispute_blocks_everything_but_evidence():  # FR-051, T113
    ctx = actions.ActionContext(has_open_dispute=True, dispute_ever_opened=True,
                                has_delivery=True)
    for state in ("HELD", "DELIVERED"):
        for role in ("BUYER", "SELLER"):
            assert actions.allowed_actions(_e(state), role, ctx) == ["SUBMIT_EVIDENCE"]


def test_dispute_only_once_and_never_after_payout_reserved():  # U5-AC2, U5-AC3
    once = actions.ActionContext(dispute_ever_opened=True)
    assert not actions.can_open_dispute(_e("HELD"), "BUYER", once)
    for state in ("RELEASE_PENDING", "REFUND_PENDING", "FUNDING_PENDING", "RELEASED"):
        assert not actions.can_open_dispute(_e(state), "SELLER", CTX)
    assert not actions.can_open_dispute(_e("HELD"), None, CTX)


def test_blocking_conflict_priority():
    reserved = actions.blocking_conflict(_e("RELEASE_PENDING"),
                                         actions.ActionContext(pending_proposal_by="BUYER"))
    assert reserved.code == "PAYOUT_RESERVED"
    dispute = actions.blocking_conflict(_e("HELD"), actions.ActionContext(
        has_open_dispute=True, pending_proposal_by="BUYER"))
    assert dispute.code == "BLOCKED_BY_DISPUTE"
    assert actions.blocking_conflict(_e("HELD"), actions.ActionContext(
        pending_proposal_by="SELLER")).code == "BLOCKED_BY_PROPOSAL"
    assert actions.blocking_conflict(_e("HELD"), CTX) is None
