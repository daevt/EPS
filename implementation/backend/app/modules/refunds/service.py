"""Full-refund proposals: U7 propose/withdraw, U8 accept/reject (T096–T098).

Rules (spec FR-040–FR-043, AS-14):
* Either party may propose from HELD/DELIVERED with no open dispute, no reserved payout and
  no other PENDING proposal; re-proposing after reject/withdraw is allowed.
* Only the proposer may withdraw; only the counterpart may respond (no self-approval).
* A PENDING proposal blocks delivery recording and Buyer release; withdrawal/rejection
  restores them and never reverts a recorded delivery.
* Acceptance atomically approves, reserves the full refund to the ORIGINAL source and moves
  the escrow to REFUND_PENDING; P3 is dispatched after commit.
Lock order: escrow -> refund_proposals.
"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.authorization import party_role
from app.core.errors import Conflict, Forbidden, NotFound
from app.core.principals import HumanPrincipal
from app.modules.audit import service as audit
from app.modules.escrow import actions
from app.modules.escrow import service as escrow_service
from app.modules.notifications import service as notifications
from app.modules.payments import service as payments
from app.modules.refunds.models import RefundProposal
from app.modules.refunds.queries import proposal_out


def load_visible(session: Session, escrow_id: uuid.UUID, principal: HumanPrincipal,
                 operation: str):
    return escrow_service.load_visible(session, escrow_id, principal, operation)


def escrow_detail(session: Session, escrow, user_id: uuid.UUID) -> dict[str, Any]:
    return escrow_service.detail(session, escrow, user_id)


def dispatch_attempt(session: Session, attempt_id: uuid.UUID) -> None:
    payments.dispatch_after_commit(session, attempt_id)


def _lock_proposal(session: Session, escrow_id: uuid.UUID,
                   proposal_id: uuid.UUID) -> RefundProposal:
    proposal = session.execute(
        select(RefundProposal).where(RefundProposal.id == proposal_id).with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if proposal is None or proposal.escrow_id != escrow_id:
        raise NotFound("Refund proposal not found")
    return proposal


def _audit(session: Session, escrow, event: str, principal: HumanPrincipal,
           proposal: RefundProposal, previous: str | None, reason: str | None = None) -> None:
    audit.record(session, actor_type="USER", actor_id=principal.user_id, event_type=event,
                 escrow_id=escrow.id, entity_type="refund_proposal", entity_id=proposal.id,
                 previous_state=previous, new_state=proposal.status, reason=reason)


def _counterpart(escrow, role: str) -> uuid.UUID:
    return escrow.seller_id if role == actions.BUYER else escrow.buyer_id


# ----------------------------------------------------------------------------- U7 propose

def propose(session: Session, escrow_id: uuid.UUID, principal: HumanPrincipal,
            reason: str) -> RefundProposal:
    escrow = escrow_service.lock_escrow(session, escrow_id)
    role = party_role(escrow, principal.user_id)
    ctx = escrow_service.action_context(session, escrow)
    if escrow.state not in actions.HELD_STATES:
        raise escrow_service.state_conflict(escrow, "Proposing a refund")
    if ctx.pending_proposal_by is not None:
        raise Conflict("PROPOSAL_PENDING", "Another refund proposal is already pending")
    blocked = actions.blocking_conflict(escrow, ctx)
    if blocked:
        raise blocked
    proposal = RefundProposal(escrow_id=escrow.id, proposer_id=principal.user_id,
                              proposer_role=role, reason=reason.strip(), status="PENDING")
    session.add(proposal)
    session.flush()
    _audit(session, escrow, "REFUND_PROPOSED", principal, proposal, None, proposal.reason)
    notifications.create(session, recipient_id=_counterpart(escrow, role), escrow_id=escrow.id,
                         type="REFUND_PROPOSED",
                         message=f"A full refund was proposed for {escrow.reference}: "
                                 f"{proposal.reason}")
    return proposal


# ----------------------------------------------------------------------------- U7 withdraw

def withdraw(session: Session, escrow_id: uuid.UUID, proposal_id: uuid.UUID,
             principal: HumanPrincipal) -> RefundProposal:
    escrow = escrow_service.lock_escrow(session, escrow_id)
    proposal = _lock_proposal(session, escrow_id, proposal_id)
    if proposal.proposer_id != principal.user_id:
        raise Forbidden("Only the proposer can withdraw this proposal", code="NOT_PROPOSER")
    if proposal.status != "PENDING":
        raise Conflict("PROPOSAL_NOT_PENDING", f"The proposal is already {proposal.status}")
    proposal.status = "WITHDRAWN"
    proposal.withdrawn_at = clock.now()
    session.flush()
    _audit(session, escrow, "REFUND_PROPOSAL_WITHDRAWN", principal, proposal, "PENDING")
    notifications.create(session, recipient_id=_counterpart(escrow, proposal.proposer_role),
                         escrow_id=escrow.id, type="REFUND_RESPONDED",
                         message=f"The refund proposal for {escrow.reference} was withdrawn.")
    return proposal


# ----------------------------------------------------------------------------- U8 respond

def respond(session: Session, escrow_id: uuid.UUID, proposal_id: uuid.UUID,
            principal: HumanPrincipal, decision: str):
    """Returns (escrow, attempt_id or None)."""
    escrow = escrow_service.lock_escrow(session, escrow_id)
    proposal = _lock_proposal(session, escrow_id, proposal_id)
    if proposal.proposer_id == principal.user_id:
        raise Forbidden("You cannot respond to your own proposal", code="SELF_APPROVAL")
    if proposal.status != "PENDING":
        raise Conflict("PROPOSAL_NOT_PENDING", f"The proposal is already {proposal.status}")
    ctx = escrow_service.action_context(session, escrow)
    if escrow.state not in actions.HELD_STATES:
        raise escrow_service.state_conflict(escrow, "Responding to a refund proposal")
    if ctx.has_open_dispute:
        raise Conflict("BLOCKED_BY_DISPUTE", "An open dispute blocks this action")

    proposal.responder_id = principal.user_id
    proposal.responded_at = clock.now()
    attempt_id = None
    if decision == "ACCEPT":
        proposal.status = "APPROVED"
        session.flush()
        attempt = payments.reserve_refund(session, escrow, trigger="U8", actor_type="USER",
                                          actor_id=principal.user_id)
        escrow_service.transition(session, escrow, "U8_ACCEPT", actor_type="USER",
                                  actor_id=principal.user_id,
                                  details={"proposal": str(proposal.id),
                                           "attempt": attempt.reference})
        attempt_id = attempt.id
        message = f"Your refund proposal for {escrow.reference} was accepted; the refund is " \
                  "being executed to the original source (simulated)."
    else:
        proposal.status = "REJECTED"
        session.flush()
        _audit(session, escrow, "REFUND_PROPOSAL_REJECTED", principal, proposal, "PENDING")
        message = f"Your refund proposal for {escrow.reference} was rejected."
    notifications.create(session, recipient_id=proposal.proposer_id, escrow_id=escrow.id,
                         type="REFUND_RESPONDED", message=message)
    return escrow, attempt_id


# ----------------------------------------------------------------------------- for U5 (Phase 6)

def invalidate_pending(session: Session, escrow, dispute_id: uuid.UUID,
                       actor_id: uuid.UUID) -> RefundProposal | None:
    """Opening a dispute invalidates a PENDING proposal (FR-051). Caller holds the lock."""
    proposal = session.execute(
        select(RefundProposal).where(RefundProposal.escrow_id == escrow.id,
                                     RefundProposal.status == "PENDING").with_for_update()
    ).scalar_one_or_none()
    if proposal is None:
        return None
    proposal.status = "INVALIDATED"
    proposal.invalidated_by_dispute_id = dispute_id
    session.flush()
    audit.record(session, actor_type="USER", actor_id=actor_id,
                 event_type="REFUND_PROPOSAL_INVALIDATED", escrow_id=escrow.id,
                 entity_type="refund_proposal", entity_id=proposal.id,
                 previous_state="PENDING", new_state="INVALIDATED",
                 details={"dispute_id": str(dispute_id)})
    return proposal


def proposal_json(proposal: RefundProposal) -> dict[str, Any]:
    return proposal_out(proposal)
