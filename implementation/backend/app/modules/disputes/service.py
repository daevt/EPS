"""Disputes: U5 open, U6 evidence, dispute read model, A1 decision (T108–T111).

Rules (spec FR-050–FR-054, AS-4, AS-17):
* U5 — either party, escrow HELD/DELIVERED, never disputed before, no reserved payout. In one
  transaction: dispute OPEN, any PENDING refund proposal INVALIDATED, optional opening proof
  stored as revision 1. Funds stay held; S2, B4, U7 and U8 are blocked while OPEN.
* U6 — either party while OPEN; append-only; each submission increments the revision.
* A1 — Admin with DISPUTE_RESOLVE; the decision must name the LATEST revision; full RELEASE
  (Bank -> Seller destination) or full REFUND (original source); reason required. The
  dispute becomes RESOLVED and the payout direction is locked for good (A1-AC7).
Lock order: escrow -> refund_proposals -> disputes (data-model.md §8.1).
"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.authorization import assert_escrow_visible, party_role
from app.core.errors import (
    Conflict,
    Forbidden,
    NotFound,
    ValidationFailed,
    register_constraint_codes,
)
from app.core.principals import HumanPrincipal
from app.modules.audit import service as audit
from app.modules.disputes import queries
from app.modules.disputes.models import Dispute, DisputeDecision, DisputeEvidence
from app.modules.escrow import actions
from app.modules.escrow import service as escrow_service
from app.modules.evidence import service as evidence_service
from app.modules.evidence.validation import (
    UploadedFile,
    ValidatedFile,
    validate_explanation,
    validate_files,
)
from app.modules.notifications import service as notifications
from app.modules.payments import service as payments
from app.modules.refunds import service as refunds

register_constraint_codes({
    "uq_disputes_escrow_id": "DISPUTE_EXISTS",
    "uq_dispute_decisions_dispute_id": "DISPUTE_RESOLVED",
    "uq_dispute_evidence_dispute_revision": "CONCURRENT_EVIDENCE",
})

MAX_REASON = 2000
DISPUTE_RESOLVE = "DISPUTE_RESOLVE"


# ----------------------------------------------------------------------------- validation

def validate_reason(reason: str | None) -> str:
    cleaned = (reason or "").strip()
    if not cleaned or len(cleaned) > MAX_REASON:
        raise ValidationFailed(f"reason must be 1-{MAX_REASON} characters",
                               code="REASON_REQUIRED",
                               errors=[{"field": "reason", "message": "required"}])
    return cleaned


def validate_opening(reason: str, explanation: str | None, uploads: list[tuple[str, bytes]]
                     ) -> tuple[str, str | None, list[ValidatedFile]]:
    """U5 input: reason required; optional proof = explanation (+ files). Files need text."""
    cleaned_reason = validate_reason(reason)
    files = validate_files([UploadedFile(n, c) for n, c in uploads])
    has_text = bool((explanation or "").strip())
    if not files and not has_text:
        return cleaned_reason, None, []
    return cleaned_reason, validate_explanation(explanation), files


def validate_evidence(explanation: str, uploads: list[tuple[str, bytes]]
                      ) -> tuple[str, list[ValidatedFile]]:
    """U6 input: whole submission validated before anything is stored (U6-AC3, U6-AC6)."""
    return (validate_explanation(explanation),
            validate_files([UploadedFile(n, c) for n, c in uploads]))


# ----------------------------------------------------------------------------- helpers

def load_visible_escrow(session: Session, escrow_id: uuid.UUID, principal: HumanPrincipal,
                        operation: str):
    return escrow_service.load_visible(session, escrow_id, principal, operation)


def _get(session: Session, dispute_id: uuid.UUID) -> Dispute:
    dispute = session.get(Dispute, dispute_id)
    if dispute is None:
        raise NotFound("Dispute not found")
    return dispute


def load_visible(session: Session, dispute_id: uuid.UUID, principal: HumanPrincipal,
                 operation: str) -> Dispute:
    """Participants, or Admins holding DISPUTE_RESOLVE; everyone else gets 404 (+ audit)."""
    dispute = _get(session, dispute_id)
    if principal.is_admin and DISPUTE_RESOLVE in principal.permissions:
        return dispute
    assert_escrow_visible(session, escrow_service.get(session, dispute.escrow_id), principal,
                          operation)
    return dispute


def _lock_dispute(session: Session, dispute_id: uuid.UUID) -> Dispute:
    """Caller already resolved the dispute via ``_get``; disputes are never deleted."""
    return session.execute(
        select(Dispute).where(Dispute.id == dispute_id).with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()


def _append_evidence(session: Session, dispute: Dispute, escrow, author_id: uuid.UUID,
                     role: str, explanation: str, files: list[ValidatedFile]
                     ) -> DisputeEvidence:
    """Caller holds the escrow and dispute locks."""
    revision = dispute.evidence_revision + 1
    evidence = DisputeEvidence(dispute_id=dispute.id, author_id=author_id, author_role=role,
                               explanation=explanation, revision=revision)
    session.add(evidence)
    session.flush()
    evidence_service.store_files(session, escrow_id=escrow.id, uploader_id=author_id,
                                 files=files, dispute_evidence_id=evidence.id)
    dispute.evidence_revision = revision
    session.flush()
    return evidence


def _counterpart(escrow, role: str) -> uuid.UUID:
    return escrow.seller_id if role == actions.BUYER else escrow.buyer_id


def dispute_json(session: Session, dispute: Dispute) -> dict[str, Any]:
    return queries.dispute_out(session, dispute)


def evidence_json(session: Session, evidence: DisputeEvidence) -> dict[str, Any]:
    return queries.evidence_out(session, evidence)


def escrow_detail(session: Session, escrow, user_id: uuid.UUID) -> dict[str, Any]:
    return escrow_service.detail(session, escrow, user_id)


def dispatch_attempt(session: Session, attempt_id: uuid.UUID) -> None:
    payments.dispatch_after_commit(session, attempt_id)


# ----------------------------------------------------------------------------- U5 open

def open_dispute(session: Session, escrow_id: uuid.UUID, principal: HumanPrincipal,
                 reason: str, explanation: str | None,
                 files: list[ValidatedFile]) -> Dispute:
    escrow = escrow_service.lock_escrow(session, escrow_id)
    role = party_role(escrow, principal.user_id)
    if role is None:
        raise NotFound("Escrow not found")
    ctx = escrow_service.action_context(session, escrow)
    if ctx.dispute_ever_opened:
        raise Conflict("DISPUTE_EXISTS", "A dispute was already opened for this escrow")
    if escrow.state not in actions.HELD_STATES:
        raise escrow_service.state_conflict(escrow, "Opening a dispute")

    dispute = Dispute(escrow_id=escrow.id, opened_by=principal.user_id, opener_role=role,
                      reason=reason, status="OPEN", evidence_revision=0)
    session.add(dispute)
    session.flush()
    invalidated = refunds.invalidate_pending(session, escrow, dispute.id, principal.user_id)
    evidence = None
    if explanation is not None:  # AS-17: opening proof is revision 1
        evidence = _append_evidence(session, dispute, escrow, principal.user_id, role,
                                    explanation, files)
    audit.record(session, actor_type="USER", actor_id=principal.user_id,
                 event_type="DISPUTE_OPENED", escrow_id=escrow.id, entity_type="dispute",
                 entity_id=dispute.id, new_state="OPEN", reason=reason,
                 details={"escrow_state": escrow.state,
                          "invalidated_proposal": str(invalidated.id) if invalidated else None,
                          "opening_evidence_revision": evidence.revision if evidence else None,
                          "files": evidence_service.audit_summary(files)})
    notifications.create(session, recipient_id=_counterpart(escrow, role), escrow_id=escrow.id,
                         type="DISPUTE_OPENED",
                         message=f"A dispute was opened on {escrow.reference}: {reason}. "
                                 "Funds stay held until an Admin decides.")
    return dispute


# ----------------------------------------------------------------------------- U6 evidence

def add_evidence(session: Session, dispute_id: uuid.UUID, principal: HumanPrincipal,
                 explanation: str, files: list[ValidatedFile]) -> DisputeEvidence:
    escrow_id = _get(session, dispute_id).escrow_id
    escrow = escrow_service.lock_escrow(session, escrow_id)
    dispute = _lock_dispute(session, dispute_id)
    role = party_role(escrow, principal.user_id)
    if role is None:
        raise NotFound("Dispute not found")
    if dispute.status != "OPEN":
        raise Conflict("DISPUTE_CLOSED", "The dispute is resolved; evidence is closed")
    evidence = _append_evidence(session, dispute, escrow, principal.user_id, role,
                                explanation, files)
    audit.record(session, actor_type="USER", actor_id=principal.user_id,
                 event_type="DISPUTE_EVIDENCE_ADDED", escrow_id=escrow.id,
                 entity_type="dispute", entity_id=dispute.id,
                 details={"revision": evidence.revision, "evidence_id": str(evidence.id),
                          "files": evidence_service.audit_summary(files)})
    notifications.create(session, recipient_id=_counterpart(escrow, role), escrow_id=escrow.id,
                         type="DISPUTE_OPENED",
                         message=f"New dispute evidence (revision {evidence.revision}) was "
                                 f"added on {escrow.reference}.")
    return evidence


# ----------------------------------------------------------------------------- read model

def get_dispute(session: Session, dispute_id: uuid.UUID,
                principal: HumanPrincipal) -> dict[str, Any]:
    return queries.dispute_out(session, load_visible(session, dispute_id, principal,
                                                     "dispute.view"))


def list_disputes(session: Session, status: str | None) -> list[dict[str, Any]]:
    stmt = select(Dispute).order_by(Dispute.opened_at, Dispute.id)
    if status:
        stmt = stmt.where(Dispute.status == status)
    return [queries.dispute_out(session, d) for d in session.execute(stmt).scalars()]


def admin_review(session: Session, dispute_id: uuid.UUID, admin_id: uuid.UUID
                 ) -> dict[str, Any]:
    """A1 review: agreement, delivery record, evidence (current revision), payments."""
    dispute = _get(session, dispute_id)
    escrow = escrow_service.get(session, dispute.escrow_id)
    return {
        "dispute": queries.dispute_out(session, dispute),
        "escrow": escrow_service.detail(session, escrow, admin_id),
        "attempts": [payments.attempt_out(a, escrow.reference)
                     for a in payments.attempts_for_escrow(session, escrow.id)],
    }


# ----------------------------------------------------------------------------- A1 decide

def _require_dispute_resolver(principal: HumanPrincipal) -> None:
    if not principal.is_admin or DISPUTE_RESOLVE not in principal.permissions:
        raise Forbidden("Requires permission DISPUTE_RESOLVE", code="PERMISSION_REQUIRED")


def decide(session: Session, principal: HumanPrincipal, dispute_id: uuid.UUID, outcome: str,
           reason: str, reviewed_revision: int):
    """Returns (escrow, attempt_id or None). attempt_id is None for an identical repeat."""
    _require_dispute_resolver(principal)
    if outcome not in ("RELEASE", "REFUND"):
        raise ValidationFailed("outcome must be RELEASE or REFUND", code="INVALID_OUTCOME")
    reason = validate_reason(reason)
    escrow_id = _get(session, dispute_id).escrow_id
    escrow = escrow_service.lock_escrow(session, escrow_id)
    dispute = _lock_dispute(session, dispute_id)

    if dispute.status == "RESOLVED":
        existing = queries.decision_for(session, dispute.id)
        if existing and (existing.outcome, existing.reason, existing.reviewed_revision) == (
                outcome, reason, reviewed_revision):
            return escrow, None  # A1-AC4: the same decision returns the recorded result
        raise Conflict("DISPUTE_RESOLVED", "The dispute already has a final decision")
    if escrow.state not in actions.HELD_STATES:
        raise escrow_service.state_conflict(escrow, "Resolving the dispute")
    if reviewed_revision != dispute.evidence_revision:
        raise Conflict("STALE_EVIDENCE_REVISION",
                       f"Evidence changed (current revision {dispute.evidence_revision}, "
                       f"reviewed {reviewed_revision}); review the new evidence first")

    now = clock.now()
    decision = DisputeDecision(dispute_id=dispute.id, admin_id=principal.user_id,
                               outcome=outcome, reason=reason,
                               reviewed_revision=reviewed_revision, decided_at=now)
    session.add(decision)
    dispute.status = "RESOLVED"
    dispute.resolved_at = now
    session.flush()
    if outcome == "RELEASE":
        attempt = payments.reserve_release(session, escrow, trigger="A1", actor_type="ADMIN",
                                           actor_id=principal.user_id, reason=reason)
        trigger = "A1_RELEASE"
        word = "release to the Seller"
    else:
        attempt = payments.reserve_refund(session, escrow, trigger="A1", actor_type="ADMIN",
                                          actor_id=principal.user_id, reason=reason)
        trigger = "A1_REFUND"
        word = "refund to the original source"
    escrow_service.transition(session, escrow, trigger, actor_type="ADMIN",
                              actor_id=principal.user_id, reason=reason,
                              details={"dispute_id": str(dispute.id), "outcome": outcome,
                                       "reviewed_revision": reviewed_revision,
                                       "attempt": attempt.reference})
    for recipient in (escrow.buyer_id, escrow.seller_id):
        notifications.create(session, recipient_id=recipient, escrow_id=escrow.id,
                             type="DISPUTE_RESOLVED",
                             message=f"The dispute on {escrow.reference} was resolved: full "
                                     f"{word} (simulated). Reason: {reason}")
    return escrow, attempt.id
