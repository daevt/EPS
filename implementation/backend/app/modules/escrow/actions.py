"""Shared eligibility predicates (T054, T080, T100, T113).

The SAME predicates guard the service commands and produce ``allowed_actions`` for the UI,
so what the UI offers can never differ from what the backend accepts (constitution II, VII).
"Reserved payout" is always ``state_machine.is_payout_reserved`` (spec §3.2).
"""

from dataclasses import dataclass

from app.core.errors import Conflict
from app.modules.escrow.models import Escrow
from app.modules.escrow.state_machine import is_payout_reserved

BUYER, SELLER = "BUYER", "SELLER"
HELD_STATES = ("HELD", "DELIVERED")


@dataclass(frozen=True)
class ActionContext:
    has_active_attempt: bool = False
    pending_proposal_by: str | None = None  # BUYER | SELLER when a proposal is PENDING
    has_open_dispute: bool = False
    dispute_ever_opened: bool = False
    has_delivery: bool = False
    evidence_ok: bool = True  # delivery satisfies the captured evidence policy (AS-10)


def blocking_conflict(escrow: Escrow, ctx: ActionContext) -> Conflict | None:
    """Spec §3.2 blocking conditions, in a stable priority order."""
    if is_payout_reserved(escrow):
        return Conflict("PAYOUT_RESERVED", "A payout is already reserved for this escrow")
    if ctx.has_open_dispute:
        return Conflict("BLOCKED_BY_DISPUTE", "An open dispute blocks this action")
    if ctx.pending_proposal_by is not None:
        return Conflict("BLOCKED_BY_PROPOSAL", "A pending refund proposal blocks this action")
    return None


def _unblocked(escrow: Escrow, ctx: ActionContext) -> bool:
    return blocking_conflict(escrow, ctx) is None


def can_respond_to_terms(escrow: Escrow, role: str | None) -> bool:
    """S1: only the Seller, only while AWAITING_SELLER."""
    return role == SELLER and escrow.state == "AWAITING_SELLER"


def can_cancel(escrow: Escrow, role: str | None) -> bool:
    """B2: only the Buyer, only before any money can have been received.

    Invariant relied upon: a PENDING/UNKNOWN or SUCCEEDED funding attempt always implies the
    escrow is FUNDING_PENDING or later, so AWAITING_SELLER/AWAITING_FUNDING guarantees that
    no funding is unresolved and none was ever received (spec T4/T5).
    """
    return role == BUYER and escrow.state in ("AWAITING_SELLER", "AWAITING_FUNDING")


def can_fund(escrow: Escrow, role: str | None, ctx: ActionContext) -> bool:
    """B3: only the Buyer, only in AWAITING_FUNDING with no unresolved attempt."""
    return role == BUYER and escrow.state == "AWAITING_FUNDING" and not ctx.has_active_attempt


def can_record_delivery(escrow: Escrow, role: str | None, ctx: ActionContext) -> bool:
    """S2: Seller, HELD, no proposal/dispute/payout (FR-014)."""
    return role == SELLER and escrow.state == "HELD" and _unblocked(escrow, ctx)


def can_confirm_release(escrow: Escrow, role: str | None, ctx: ActionContext) -> bool:
    """B4: Buyer, DELIVERED, evidence policy satisfied, nothing blocking (FR-015)."""
    return (role == BUYER and escrow.state == "DELIVERED" and ctx.evidence_ok
            and _unblocked(escrow, ctx))


def can_propose_refund(escrow: Escrow, role: str | None, ctx: ActionContext) -> bool:
    """U7 propose: either party, HELD/DELIVERED, no dispute, no payout, no pending proposal."""
    return role in (BUYER, SELLER) and escrow.state in HELD_STATES and _unblocked(escrow, ctx)


def can_withdraw_refund(escrow: Escrow, role: str | None, ctx: ActionContext) -> bool:
    """U7 withdraw: only the proposer of the PENDING proposal."""
    return role is not None and ctx.pending_proposal_by == role


def can_respond_refund(escrow: Escrow, role: str | None, ctx: ActionContext) -> bool:
    """U8: only the counterpart of the proposer; no dispute or reserved payout."""
    return (role in (BUYER, SELLER) and ctx.pending_proposal_by not in (None, role)
            and escrow.state in HELD_STATES and not ctx.has_open_dispute
            and not is_payout_reserved(escrow))


def can_open_dispute(escrow: Escrow, role: str | None, ctx: ActionContext) -> bool:
    """U5: either party, HELD/DELIVERED, never disputed before, no reserved payout (FR-050).

    A PENDING refund proposal does NOT block opening: the dispute invalidates it (FR-051).
    """
    return (role in (BUYER, SELLER) and escrow.state in HELD_STATES
            and not ctx.dispute_ever_opened and not is_payout_reserved(escrow))


def can_submit_evidence(escrow: Escrow, role: str | None, ctx: ActionContext) -> bool:
    """U6: either party while the dispute is OPEN (FR-052)."""
    return role in (BUYER, SELLER) and ctx.has_open_dispute


def allowed_actions(escrow: Escrow, role: str | None, ctx: ActionContext) -> list[str]:
    actions: list[str] = []
    if can_respond_to_terms(escrow, role):
        actions += ["ACCEPT_TERMS", "REJECT_TERMS"]
    if can_cancel(escrow, role):
        actions.append("CANCEL")
    if can_fund(escrow, role, ctx):
        actions.append("FUND")
    if can_record_delivery(escrow, role, ctx):
        actions.append("RECORD_DELIVERY")
    if can_confirm_release(escrow, role, ctx):
        actions.append("CONFIRM_RELEASE")
    if can_propose_refund(escrow, role, ctx):
        actions.append("PROPOSE_REFUND")
    if can_withdraw_refund(escrow, role, ctx):
        actions.append("WITHDRAW_REFUND")
    if can_respond_refund(escrow, role, ctx):
        actions.append("RESPOND_REFUND")
    if can_open_dispute(escrow, role, ctx):
        actions.append("OPEN_DISPUTE")
    if can_submit_evidence(escrow, role, ctx):
        actions.append("SUBMIT_EVIDENCE")
    return actions
