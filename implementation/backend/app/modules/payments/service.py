"""Payment attempts: creation, payout reservation, two-phase dispatch (T072, T077, T078).

Rules (research.md R6, spec FR-020–FR-027):
* An attempt is created inside the caller's transaction (escrow row already locked) and
  committed BEFORE any provider call.
* ``dispatch_after_commit`` calls the provider outside any database transaction, then
  records the outcome in a new transaction (escrow lock -> attempt lock). It never
  overwrites a status already made final by an early callback, and never sets FAILED.
* Release always goes to the Bank and the escrow's fixed Seller destination; refunds always
  go to the original funding provider and source. No parameter can redirect money.
This module never imports the escrow module (no cycle); it locks escrow rows via core.
"""

import secrets
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, register_constraint_codes
from app.core.locking import lock_escrow_row
from app.db import transaction
from app.modules.audit import service as audit
from app.modules.payments import repository
from app.modules.payments.models import NON_FINAL, PaymentAttempt
from app.modules.payments.providers import registry
from app.modules.payments.providers.base import DispatchOutcome, PaymentInstruction, ProviderKind

register_constraint_codes({
    "uq_attempt_active_per_escrow": "ATTEMPT_ACTIVE",
    "uq_funding_success_per_escrow": "FUNDING_ALREADY_SUCCEEDED",
    "uq_payout_success_per_escrow": "PAYOUT_ALREADY_SUCCEEDED",
    "ck_payment_attempts_release_via_bank": "RELEASE_PROVIDER_INVALID",
})


def _new_reference(session: Session) -> str:
    for _ in range(10):
        ref = "PAY-" + secrets.token_hex(6).upper()
        if not repository.reference_exists(session, ref):
            return ref
    raise RuntimeError("could not allocate a unique payment reference")


# ----------------------------------------------------------------------------- queries

def has_active_attempt(session: Session, escrow_id: uuid.UUID) -> bool:
    return repository.active_for_escrow(session, escrow_id) is not None


def attempt_out(attempt: PaymentAttempt, escrow_reference: str | None = None) -> dict[str, Any]:
    return {
        "id": attempt.id,
        "reference": attempt.reference,
        "escrow_reference": escrow_reference,
        "kind": attempt.kind,
        "provider": attempt.provider,
        "amount_vnd": attempt.amount_vnd,
        "status": attempt.status,
        "retry_of": attempt.retry_of_attempt_id,
        "created_at": attempt.created_at,
        "finalized_at": attempt.finalized_at,
    }


def summary_for_escrow(session: Session, escrow_id: uuid.UUID,
                       escrow_reference: str | None = None) -> dict[str, Any]:
    """U4 payment status: PENDING/UNKNOWN is shown as pending, never as paid (U4-AC2)."""
    latest = repository.latest_for_escrow(session, escrow_id)
    return {
        "current_attempt": attempt_out(latest, escrow_reference) if latest else None,
        "is_pending": bool(latest and latest.status in NON_FINAL),
    }


def attempts_for_escrow(session: Session, escrow_id: uuid.UUID) -> list[PaymentAttempt]:
    return repository.for_escrow(session, escrow_id)


# ----------------------------------------------------------------------------- creation

def create_attempt(
    session: Session,
    *,
    escrow: Any,
    kind: str,
    provider: str,
    counterparty_ref: str | None,
    trigger: str,
    actor_type: str,
    actor_id: uuid.UUID | None,
    reason: str | None = None,
    retry_of: uuid.UUID | None = None,
) -> PaymentAttempt:
    """Create one PENDING attempt for the full escrow amount (caller holds the escrow lock)."""
    if repository.active_for_escrow(session, escrow.id) is not None:
        raise Conflict("ATTEMPT_ACTIVE", "Another payment operation is still unresolved")
    attempt = repository.add(session, PaymentAttempt(
        reference=_new_reference(session),
        escrow_id=escrow.id,
        kind=kind,
        provider=provider,
        amount_vnd=escrow.amount_vnd,
        currency="VND",
        counterparty_ref=counterparty_ref,
        status="PENDING",
        retry_of_attempt_id=retry_of,
        initiated_by_type=actor_type,
        initiated_by_id=actor_id,
        initiation_trigger=trigger,
        initiation_reason=reason,
    ))
    audit.record(
        session,
        actor_type=actor_type,
        actor_id=actor_id,
        event_type="FUNDING_ATTEMPT_CREATED" if kind == "FUNDING" else "PAYOUT_RESERVED",
        escrow_id=escrow.id,
        entity_type="payment_attempt",
        entity_id=attempt.id,
        new_state="PENDING",
        reason=reason,
        details={"reference": attempt.reference, "kind": kind, "provider": provider,
                 "amount_vnd": attempt.amount_vnd, "trigger": trigger,
                 "retry_of": str(retry_of) if retry_of else None},
    )
    return attempt


def reserve_release(session: Session, escrow: Any, *, trigger: str, actor_type: str,
                    actor_id: uuid.UUID | None, reason: str | None = None,
                    retry_of: uuid.UUID | None = None) -> PaymentAttempt:
    """Full release via the Bank to the Seller destination fixed at creation (FR-022)."""
    return create_attempt(session, escrow=escrow, kind="RELEASE", provider="BANK",
                          counterparty_ref=escrow.seller_destination_ref, trigger=trigger,
                          actor_type=actor_type, actor_id=actor_id, reason=reason,
                          retry_of=retry_of)


def reserve_refund(session: Session, escrow: Any, *, trigger: str, actor_type: str,
                   actor_id: uuid.UUID | None, reason: str | None = None,
                   retry_of: uuid.UUID | None = None) -> PaymentAttempt:
    """Full refund via the ORIGINAL provider to the ORIGINAL source (FR-023, AS-13)."""
    if not escrow.funding_provider or not escrow.funding_source_ref:
        raise Conflict("NO_FUNDING_SOURCE", "Escrow has no confirmed funding source")
    return create_attempt(session, escrow=escrow, kind="REFUND",
                          provider=escrow.funding_provider,
                          counterparty_ref=escrow.funding_source_ref, trigger=trigger,
                          actor_type=actor_type, actor_id=actor_id, reason=reason,
                          retry_of=retry_of)


# ----------------------------------------------------------------------------- A5 support

PAYOUT_PENDING_STATE = {"RELEASE": "RELEASE_PENDING", "REFUND": "REFUND_PENDING"}


def get_attempt(session: Session, attempt_id: uuid.UUID) -> PaymentAttempt | None:
    return repository.get(session, attempt_id)


def lock_attempt(session: Session, attempt_id: uuid.UUID) -> PaymentAttempt | None:
    """Caller already holds the escrow lock (lock order escrow -> attempt)."""
    return repository.get_for_update(session, attempt_id)


def retry_blocker(session: Session, attempt: PaymentAttempt, escrow_state: str) -> str | None:
    """Why a same-direction retry is NOT allowed (spec FR-027, AS-20), or None if it is."""
    if attempt.kind == "FUNDING":
        return "Funding is never retried by an Admin; the Buyer funds again (B3)"
    if attempt.status != "FAILED":
        return f"Only a provider-confirmed FAILED payout can be retried ({attempt.status})"
    if escrow_state != PAYOUT_PENDING_STATE[attempt.kind]:
        return f"The escrow is {escrow_state}, not awaiting this payout"
    if repository.has_retry(session, attempt.id):
        # Any later payout attempt is a retry of an earlier one, so this also covers
        # "an active attempt exists"; create_attempt + uq_attempt_active_per_escrow
        # enforce single-active independently.
        return "A newer attempt already exists for this payout"
    return None


def create_retry(session: Session, escrow: Any, failed: PaymentAttempt, *,
                 actor_id: uuid.UUID, reason: str) -> PaymentAttempt:
    """One linked attempt with IDENTICAL kind, provider, amount and beneficiary/source."""
    return create_attempt(session, escrow=escrow, kind=failed.kind, provider=failed.provider,
                          counterparty_ref=failed.counterparty_ref, trigger="A5_RETRY",
                          actor_type="ADMIN", actor_id=actor_id, reason=reason,
                          retry_of=failed.id)


def worklist(session: Session, statuses: list[str] | None) -> list[PaymentAttempt]:
    return repository.worklist(session, statuses)


def flags_out(session: Session, status: str | None) -> list[dict[str, Any]]:
    return [{"id": f.id, "provider": f.provider, "attempt_reference": ref, "reason": f.reason,
             "status": f.status, "occurrence_count": f.occurrence_count,
             "created_at": f.created_at, "last_seen_at": f.last_seen_at,
             "closed_at": f.closed_at}
            for f, ref in repository.flags(session, status)]


def query_provider(attempt: PaymentAttempt):
    """Status query by the ORIGINAL reference at the ORIGINAL provider (no DB access)."""
    return registry.get_adapter(attempt.provider).query_status(attempt.reference)


# ----------------------------------------------------------------------------- dispatch

def dispatch_after_commit(session: Session, attempt_id: uuid.UUID) -> DispatchOutcome | None:
    """Send the instruction (no DB transaction open), then record the dispatch outcome."""
    session.commit()  # never hold a transaction across network I/O
    attempt = repository.get(session, attempt_id)
    if attempt is None or attempt.status not in NON_FINAL:
        return None
    instruction = PaymentInstruction(
        eps_reference=attempt.reference,
        kind=ProviderKind(attempt.kind),
        amount_vnd=attempt.amount_vnd,
        currency="VND",
        counterparty_ref=attempt.counterparty_ref,
        callback_url=registry.callback_url(attempt.provider),
    )
    escrow_id = attempt.escrow_id
    session.commit()
    outcome = registry.get_adapter(attempt.provider).dispatch(instruction)

    with transaction(session):
        lock_escrow_row(session, escrow_id)
        current = repository.get_for_update(session, attempt_id)
        if current is None or current.status not in NON_FINAL:
            return outcome  # an early callback already finalized it
        if outcome.status == "ACCEPTED":
            current.provider_ref = current.provider_ref or outcome.provider_ref
            current.dispatched_at = clock.now()
            event = "ATTEMPT_DISPATCHED"
        else:
            if current.status == "PENDING":
                current.status = "UNKNOWN"  # timeout/ambiguous: never FAILED (FR-026)
            event = "ATTEMPT_UNKNOWN"
        session.flush()
        audit.record(session, actor_type="SYSTEM", event_type=event, escrow_id=escrow_id,
                     entity_type="payment_attempt", entity_id=current.id,
                     new_state=current.status,
                     details={"reference": current.reference, "dispatch": outcome.status,
                              "detail": outcome.detail, "provider_ref": current.provider_ref})
    return outcome
