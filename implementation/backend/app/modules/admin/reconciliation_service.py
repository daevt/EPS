"""A5 Reconcile Pending Transactions / Retry Confirmed-Failed Transfers (T120, T121).

* Status query: asks the ORIGINAL provider by the ORIGINAL reference (outside any database
  transaction) and applies the answer through the SAME confirmation service as callbacks
  (``apply_in_transaction``), so locking, matching, duplicates and the FR-032 NOT_FOUND
  guard are identical. An unreachable provider changes nothing (outcome UNAVAILABLE).
* Retry: only a RELEASE/REFUND attempt that the provider confirmed FAILED, whose escrow is
  still awaiting that payout and that has no active or newer attempt. It creates ONE linked
  attempt with identical kind, provider, amount and beneficiary/source. Funding is never
  retried here: the Buyer funds again (B3).
* There is deliberately NO function to mark an attempt successful, set a money-final state
  or change payout direction (FR-074, A5-AC6).
"""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.principals import HumanPrincipal
from app.modules.audit import service as audit
from app.modules.escrow import service as escrow_service
from app.modules.payments import confirmation
from app.modules.payments import service as payments
from app.modules.payments.models import FINAL, PaymentAttempt
from app.modules.payments.providers.base import QueryUnavailable, VerifiedProviderResult

RECONCILE = "RECONCILE"
MAX_REASON = 1000


def _require(principal: HumanPrincipal) -> None:
    if not principal.is_admin or RECONCILE not in principal.permissions:
        raise Forbidden("Requires permission RECONCILE", code="PERMISSION_REQUIRED")


def load_attempt(session: Session, attempt_id: uuid.UUID) -> PaymentAttempt:
    attempt = payments.get_attempt(session, attempt_id)
    if attempt is None:
        raise NotFound("Payment attempt not found")
    return attempt


def _escrow_ref_and_state(session: Session, attempt: PaymentAttempt) -> tuple[str, str]:
    escrow = escrow_service.get(session, attempt.escrow_id)
    return escrow.reference, escrow.state


def result_out(session: Session, attempt: PaymentAttempt, reported: str | None,
               outcome: str) -> dict[str, Any]:
    session.refresh(attempt)
    reference, state = _escrow_ref_and_state(session, attempt)
    return {
        "attempt": payments.attempt_out(attempt, reference),
        "provider_reported_status": reported,
        "outcome": outcome,
        "escrow_state": state,
        "retry_allowed": payments.retry_blocker(session, attempt, state) is None,
    }


def ask_provider(attempt: PaymentAttempt) -> VerifiedProviderResult | QueryUnavailable | None:
    """Network call, made BEFORE the command transaction. None = already final (no call)."""
    if attempt.status in FINAL:
        return None
    return payments.query_provider(attempt)


def apply_query_result(session: Session, principal: HumanPrincipal, attempt_id: uuid.UUID,
                       answer: VerifiedProviderResult | QueryUnavailable | None
                       ) -> dict[str, Any]:
    """Inside the caller's transaction: apply via the confirmation service and audit."""
    _require(principal)
    attempt = load_attempt(session, attempt_id)
    if answer is None:
        outcome, reported = "DUPLICATE", None  # final already: nothing to reconcile
    elif isinstance(answer, QueryUnavailable):
        outcome, reported = "UNAVAILABLE", "TIMEOUT"  # A5-AC2: nothing changes
    else:
        outcome = confirmation.apply_in_transaction(session, answer)
        reported = "MISMATCH" if outcome == confirmation.MISMATCH else answer.status
    audit.record(session, actor_type="ADMIN", actor_id=principal.user_id,
                 event_type="RECONCILIATION_QUERIED", escrow_id=attempt.escrow_id,
                 entity_type="payment_attempt", entity_id=attempt.id,
                 new_state=attempt.status,
                 details={"reference": attempt.reference, "provider": attempt.provider,
                          "reported_status": reported, "outcome": outcome,
                          "unavailable_detail": answer.detail
                          if isinstance(answer, QueryUnavailable) else None})
    return result_out(session, attempt, reported, outcome)


def retry_payout(session: Session, principal: HumanPrincipal, attempt_id: uuid.UUID,
                 reason: str) -> PaymentAttempt:
    """Returns the new linked attempt; the caller dispatches it after commit."""
    _require(principal)
    cleaned = (reason or "").strip()
    if not cleaned or len(cleaned) > MAX_REASON:
        raise ValidationFailed(f"reason must be 1-{MAX_REASON} characters",
                               code="REASON_REQUIRED",
                               errors=[{"field": "reason", "message": "required"}])
    escrow_id = load_attempt(session, attempt_id).escrow_id
    escrow = escrow_service.lock_escrow(session, escrow_id)    # lock 1: escrow
    failed = payments.lock_attempt(session, attempt_id)        # lock 2: attempt
    blocker = payments.retry_blocker(session, failed, escrow.state)
    if blocker:
        raise Conflict("RETRY_NOT_ALLOWED", blocker)
    retry = payments.create_retry(session, escrow, failed, actor_id=principal.user_id,
                                  reason=cleaned)
    audit.record(session, actor_type="ADMIN", actor_id=principal.user_id,
                 event_type="PAYOUT_RETRY_REQUESTED", escrow_id=escrow.id,
                 entity_type="payment_attempt", entity_id=retry.id, reason=cleaned,
                 details={"retry_of": failed.reference, "reference": retry.reference,
                          "kind": retry.kind, "provider": retry.provider,
                          "amount_vnd": retry.amount_vnd})
    return retry


def attempt_json(session: Session, attempt: PaymentAttempt) -> dict[str, Any]:
    reference, _ = _escrow_ref_and_state(session, attempt)
    return payments.attempt_out(attempt, reference)


def worklist(session: Session, statuses: list[str] | None) -> list[dict[str, Any]]:
    return [attempt_json(session, a) for a in payments.worklist(session, statuses)]


def flags(session: Session, status: str | None) -> list[dict[str, Any]]:
    return payments.flags_out(session, status)


def dispatch(session: Session, attempt_id: uuid.UUID) -> None:
    payments.dispatch_after_commit(session, attempt_id)
