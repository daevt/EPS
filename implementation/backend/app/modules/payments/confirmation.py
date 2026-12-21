"""PaymentConfirmationService — the ONLY code that finalizes payment attempts (T073).

Implements data-model.md §8.3 for both provider callbacks and A5 status queries:

1. Unauthenticated messages are recorded (no message id), grouped into an hourly flag and
   never applied (analysis H1, L6).
2. Unknown references are recorded and flagged.
3. Lock order: escrow row, then attempt row.
4. Authenticated duplicates (same provider message id) are acknowledged without effect.
5. A final attempt never changes: same result -> DUPLICATE, opposite -> CONTRADICTION (flag),
   stale PENDING -> STALE_IGNORED.
6. PENDING -> NON_FINAL; NOT_FOUND -> FAILED only via status query and only after
   dispatch timeout + grace (spec FR-032), otherwise NON_FINAL.
7. Every field must match (provider, kind, amount, VND, counterparty/source, provider ref);
   otherwise MISMATCH (flag), nothing applied.
8. SUCCEEDED -> attempt SUCCEEDED + escrow T7/T14/T15; FAILED -> attempt FAILED + escrow T8
   for funding, payouts stay reserved (direction locked).
All in ONE transaction.
"""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import clock
from app.db import transaction
from app.modules.audit import service as audit
from app.modules.escrow import service as escrow_service
from app.modules.payments import repository
from app.modules.payments.models import (
    FINAL,
    PaymentAttempt,
    ProviderMessage,
    ReconciliationFlag,
)
from app.modules.payments.providers.base import VerifiedProviderResult

APPLIED, DUPLICATE, NON_FINAL = "APPLIED", "DUPLICATE", "NON_FINAL"
STALE, MISMATCH, CONTRADICTION = "STALE_IGNORED", "MISMATCH", "CONTRADICTION"
UNAUTHENTICATED, UNKNOWN_ATTEMPT = "UNAUTHENTICATED", "UNKNOWN_ATTEMPT"
FLAGGED = {MISMATCH, CONTRADICTION, UNKNOWN_ATTEMPT}


def _record_message(session: Session, r: VerifiedProviderResult, outcome: str,
                    attempt: PaymentAttempt | None) -> ProviderMessage:
    return repository.add(session, ProviderMessage(
        provider=r.provider,
        provider_message_id=r.provider_message_id if r.signature_valid else None,
        channel=r.channel,
        attempt_reference=r.eps_reference or None,
        payment_attempt_id=attempt.id if attempt else None,
        reported_status=r.status,
        reported_amount_vnd=r.amount_vnd,
        reported_currency=r.currency,
        reported_counterparty_ref=r.counterparty_ref,
        reported_source_ref=r.source_ref,
        signature_valid=r.signature_valid,
        outcome=outcome,
        raw_payload={**r.raw_payload,
                     **({} if r.signature_valid or not r.provider_message_id
                        else {"claimed_message_id": r.provider_message_id})},
    ))


def _flag(session: Session, r: VerifiedProviderResult, reason: str,
          message: ProviderMessage, attempt: PaymentAttempt | None) -> None:
    repository.add(session, ReconciliationFlag(
        provider=r.provider, payment_attempt_id=attempt.id if attempt else None,
        provider_message_id=message.id, reason=reason, status="OPEN",
    ))


def _upsert_unauthenticated_flag(session: Session, provider: str) -> None:
    now = clock.now()
    window = now.replace(minute=0, second=0, microsecond=0)
    stmt = insert(ReconciliationFlag).values(
        id=uuid.uuid4(), provider=provider, reason="UNAUTHENTICATED", status="OPEN",
        occurrence_count=1, window_start=window, created_at=now, last_seen_at=now,
    ).on_conflict_do_update(
        index_elements=["provider", "window_start"],
        index_where=text("reason = 'UNAUTHENTICATED'"),
        set_={"occurrence_count": ReconciliationFlag.occurrence_count + 1,
              "last_seen_at": now},
    )
    session.execute(stmt)


def _audit(session: Session, r: VerifiedProviderResult, outcome: str,
           attempt: PaymentAttempt | None, extra: dict[str, Any] | None = None) -> None:
    audit.record(
        session,
        actor_type="PROVIDER",
        actor_id=r.provider,
        event_type=("PROVIDER_MESSAGE_QUARANTINED" if outcome in FLAGGED | {UNAUTHENTICATED}
                    else "PROVIDER_MESSAGE_RECEIVED"),
        escrow_id=attempt.escrow_id if attempt else None,
        entity_type="payment_attempt" if attempt else None,
        entity_id=attempt.id if attempt else None,
        new_state=attempt.status if attempt else None,
        details={"channel": r.channel, "outcome": outcome, "reported_status": r.status,
                 "reference": r.eps_reference, "provider_message_id": r.provider_message_id,
                 **(extra or {})},
    )


def _mismatch(attempt: PaymentAttempt, r: VerifiedProviderResult) -> str | None:
    if r.provider != attempt.provider:
        return "provider"
    if r.kind != attempt.kind:
        return "kind"
    if r.amount_vnd != attempt.amount_vnd:
        return "amount"
    if r.currency != attempt.currency:
        return "currency"
    if attempt.counterparty_ref is not None and r.counterparty_ref != attempt.counterparty_ref:
        return "counterparty"
    if attempt.provider_ref and r.provider_ref and r.provider_ref != attempt.provider_ref:
        return "provider_ref"
    if attempt.kind == "FUNDING" and r.status == "SUCCEEDED":
        if not r.source_ref:
            return "source"
        if attempt.provider == "BANK" and r.source_ref != attempt.counterparty_ref:
            return "source"
    return None


def _not_found_is_final(attempt: PaymentAttempt) -> bool:
    s = get_settings()
    age = clock.now() - attempt.created_at
    return age > timedelta(seconds=s.PROVIDER_DISPATCH_TIMEOUT_SECONDS
                           + s.PROVIDER_NOT_FOUND_GRACE_SECONDS)


def _decide(attempt: PaymentAttempt, r: VerifiedProviderResult) -> tuple[str, str | None]:
    """Return (outcome, detail). Pure: no side effects."""
    if attempt.status in FINAL:
        same = (r.status == attempt.status
                or (r.status == "NOT_FOUND" and attempt.status == "FAILED"))
        if same:
            return DUPLICATE, None
        if r.status in ("PENDING", None):
            return STALE, None
        return CONTRADICTION, f"reported {r.status} after final {attempt.status}"
    if r.status is None:
        return MISMATCH, "status"
    if r.status == "PENDING":
        return NON_FINAL, None
    if r.status == "NOT_FOUND":
        if r.channel != "STATUS_QUERY":
            return MISMATCH, "not_found_via_callback"
        return (APPLIED, "not_found_accepted") if _not_found_is_final(attempt) else (
            NON_FINAL, "not_found_within_grace")
    reason = _mismatch(attempt, r)
    if reason:
        return MISMATCH, reason
    return APPLIED, None


def _finalize(session: Session, escrow: Any, attempt: PaymentAttempt,
              r: VerifiedProviderResult, message: ProviderMessage) -> None:
    now = clock.now()
    succeeded = r.status == "SUCCEEDED"
    attempt.status = "SUCCEEDED" if succeeded else "FAILED"
    attempt.finalized_at = now
    attempt.last_result_at = now
    attempt.provider_ref = attempt.provider_ref or r.provider_ref
    if not succeeded:
        attempt.failure_code = r.failure_code or ("NOT_FOUND" if r.status == "NOT_FOUND"
                                                  else "PROVIDER_FAILED")
    if succeeded and attempt.kind == "FUNDING":
        attempt.confirmed_source_ref = r.source_ref
    session.flush()

    if attempt.kind == "FUNDING":
        if succeeded:
            escrow_service.record_funding_confirmed(session, escrow, provider=attempt.provider,
                                                    source_ref=r.source_ref or "")
        else:
            escrow_service.record_funding_failed(session, escrow, provider=attempt.provider)
    elif succeeded:
        escrow_service.record_payout_confirmed(session, escrow, attempt.kind,
                                               provider=attempt.provider)
    else:
        # Payout direction stays locked (escrow remains *_PENDING); only an A5
        # same-direction retry may follow (spec FR-027, FR-054).
        audit.record(session, actor_type="PROVIDER", actor_id=attempt.provider,
                     event_type="PAYOUT_FAILED", escrow_id=attempt.escrow_id,
                     entity_type="payment_attempt", entity_id=attempt.id,
                     previous_state="PENDING", new_state="FAILED",
                     details={"reference": attempt.reference, "kind": attempt.kind,
                              "failure_code": attempt.failure_code})

    for flag in repository.open_flags_for_attempt(session, attempt.id):
        flag.status = "CLOSED"
        flag.closed_at = now
        flag.closed_by_message_id = message.id
    session.flush()


def apply(session: Session, r: VerifiedProviderResult) -> str:
    """Process one provider result atomically (own transaction) and return its outcome."""
    with transaction(session):
        return apply_in_transaction(session, r)


def apply_in_transaction(session: Session, r: VerifiedProviderResult) -> str:
    """Same as ``apply`` but inside the CALLER's transaction (A5 status query: the result,
    its audit row and the idempotency record commit together). Never commits."""
    if not r.signature_valid:
        _record_message(session, r, UNAUTHENTICATED, None)
        _upsert_unauthenticated_flag(session, r.provider)
        _audit(session, r, UNAUTHENTICATED, None)
        return UNAUTHENTICATED

    found = repository.by_reference(session, r.eps_reference) if r.eps_reference else None
    if found is None:
        if r.provider_message_id and repository.message_exists(
                session, r.provider, r.provider_message_id):
            return DUPLICATE
        message = _record_message(session, r, UNKNOWN_ATTEMPT, None)
        _flag(session, r, UNKNOWN_ATTEMPT, message, None)
        _audit(session, r, UNKNOWN_ATTEMPT, None)
        return UNKNOWN_ATTEMPT

    escrow = escrow_service.lock_escrow(session, found.escrow_id)  # lock 1: escrow
    attempt = repository.get_for_update(session, found.id)         # lock 2: attempt
    assert attempt is not None

    if r.provider_message_id and repository.message_exists(
            session, r.provider, r.provider_message_id):
        _audit(session, r, DUPLICATE, attempt, {"duplicate_of": "message_id"})
        return DUPLICATE

    outcome, detail = _decide(attempt, r)
    if outcome == APPLIED and not escrow_service.payment_result_allowed(escrow,
                                                                        attempt.kind):
        outcome, detail = CONTRADICTION, "escrow not awaiting this result"

    message = _record_message(session, r, outcome, attempt)
    if outcome in FLAGGED:
        _flag(session, r, outcome, message, attempt)
    if outcome == NON_FINAL:
        attempt.last_result_at = clock.now()
        session.flush()
    if outcome == APPLIED:
        _finalize(session, escrow, attempt, r, message)
    _audit(session, r, outcome, attempt, {"detail": detail} if detail else None)
    return outcome
