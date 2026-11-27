"""Escrow commands and read models: B1 create, S1 respond, B2 cancel, U4 view (T051–T055).

Command pattern (data-model.md §8.1): the caller first resolves visibility (which may
commit an ACCESS_DENIED audit row), then runs the command inside ``run_idempotent``; the
command locks the escrow row, re-checks guards, applies the state machine, audits and
notifies — all in one transaction.
"""

import uuid
from typing import Any

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core import clock
from app.core.authorization import assert_escrow_visible, party_role
from app.core.errors import Conflict, Forbidden, NotFound, Unavailable, ValidationFailed
from app.core.principals import HumanPrincipal, MerchantPrincipal
from app.modules.delivery import queries as delivery_queries
from app.modules.disputes import queries as dispute_queries
from app.modules.escrow import actions, repository, state_machine
from app.modules.escrow.models import TRANSACTION_TYPES, Escrow, EscrowTerms
from app.modules.notifications import service as notifications
from app.modules.payments import service as payments
from app.modules.policy import service as policy
from app.modules.refunds import queries as refund_queries
from app.modules.users import service as users

Principal = HumanPrincipal | MerchantPrincipal
MAX_TEXT = 4000


# ----------------------------------------------------------------------------- helpers

def _unavailable(exc: Exception) -> Unavailable:
    return Unavailable("Escrow data is temporarily unavailable",
                       code="TEMPORARILY_UNAVAILABLE")


def load_visible(session: Session, escrow_id: uuid.UUID, principal: Principal,
                 operation: str) -> Escrow:
    """Fetch an escrow the principal may see; 404 (+ audit) otherwise. Call before commands."""
    try:
        escrow = repository.get(session, escrow_id)
    except OperationalError as exc:
        raise _unavailable(exc) from exc
    if escrow is None:
        raise NotFound("Escrow not found")
    assert_escrow_visible(session, escrow, principal, operation)
    return escrow


def _clean_text(value: str, field: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned or len(cleaned) > MAX_TEXT:
        raise ValidationFailed(f"{field} must be 1-{MAX_TEXT} characters",
                               code="INVALID_TERMS",
                               errors=[{"field": field, "message": "1-4000 characters"}])
    return cleaned


def get(session: Session, escrow_id: uuid.UUID) -> Escrow | None:
    """Plain lookup for other modules (no visibility check, no lock)."""
    return repository.get(session, escrow_id)


def evidence_required(session: Session, escrow: Escrow) -> bool:
    """Whether the escrow's CAPTURED policy requires delivery attachments (S2-AC3)."""
    snapshot = policy.snapshot_for(session, escrow.id)
    return bool(snapshot and policy.evidence_required(snapshot, escrow.transaction_type))


def action_context(session: Session, escrow: Escrow) -> actions.ActionContext:
    """Facts other modules contribute to eligibility (read-only queries, no cycles)."""
    pending = refund_queries.pending_for_escrow(session, escrow.id)
    attachments = delivery_queries.attachment_count(session, escrow.id)
    has_delivery = attachments is not None
    evidence_ok = has_delivery and (attachments > 0 or not evidence_required(session, escrow))
    dispute = dispute_queries.for_escrow(session, escrow.id)
    return actions.ActionContext(
        has_active_attempt=payments.has_active_attempt(session, escrow.id),
        pending_proposal_by=pending.proposer_role if pending else None,
        has_open_dispute=dispute is not None and dispute.status == "OPEN",
        dispute_ever_opened=dispute is not None,
        has_delivery=has_delivery,
        evidence_ok=evidence_ok,
    )


_action_context = action_context


def state_conflict(escrow: Escrow, action: str) -> Conflict:
    if state_machine.is_payout_reserved(escrow):
        return Conflict("PAYOUT_RESERVED", "A payout is already reserved for this escrow")
    return Conflict("INVALID_STATE", f"{action} is not allowed while the escrow is "
                                     f"{escrow.state}")


def transition(session: Session, escrow: Escrow, trigger: str, *, actor_type: str,
               actor_id: Any = None, reason: str | None = None,
               details: dict[str, Any] | None = None) -> str:
    """State transition entry point for other modules (delegates to the state machine)."""
    return state_machine.apply(session, escrow, trigger, actor_type=actor_type,
                               actor_id=actor_id, reason=reason, details=details)


# ----------------------------------------------------------------------------- B1 create

def create_escrow(
    session: Session,
    *,
    buyer_id: uuid.UUID,
    seller_login: str,
    transaction_type: str,
    amount_vnd: int,
    deliverable_description: str,
    acceptance_criteria: str,
    actor_type: str = "USER",
    actor_id: Any = None,
    merchant_client_id: uuid.UUID | None = None,
) -> Escrow:
    """B1 / B1.API business rules (spec FR-011). Runs inside the caller's transaction."""
    if transaction_type not in TRANSACTION_TYPES:
        raise ValidationFailed("transaction_type must be GOODS or SERVICES",
                               code="INVALID_TRANSACTION_TYPE")
    if isinstance(amount_vnd, bool) or not isinstance(amount_vnd, int) or amount_vnd <= 0:
        raise ValidationFailed("amount_vnd must be a whole VND amount greater than 0",
                               code="INVALID_AMOUNT")
    deliverable = _clean_text(deliverable_description, "deliverable_description")
    criteria = _clean_text(acceptance_criteria, "acceptance_criteria")

    buyer = users.get(session, buyer_id)
    if buyer is None or buyer.status != "ACTIVE":
        raise ValidationFailed("Buyer must be an existing active account", code="UNKNOWN_BUYER")
    seller = users.get_by_login(session, seller_login)
    if seller is None or seller.status != "ACTIVE":
        raise ValidationFailed("Seller must be an existing active account",
                               code="UNKNOWN_SELLER")
    if users.is_admin(buyer) or users.is_admin(seller):
        raise ValidationFailed("Admin accounts cannot be escrow parties", code="ADMIN_PARTY")
    if buyer.id == seller.id:
        raise ValidationFailed("Buyer and Seller must be different accounts", code="SELF_TRADE")
    destination = users.payout_destination(session, seller.id)
    if destination is None:  # every ACTIVE ordinary account has one (FR-007)
        raise ValidationFailed("Seller has no simulated payout destination",
                               code="UNKNOWN_SELLER")

    escrow = Escrow(
        id=uuid.uuid4(),
        reference=repository.new_reference(session),
        buyer_id=buyer.id,
        seller_id=seller.id,
        created_via="MERCHANT" if merchant_client_id else "USER",
        merchant_client_id=merchant_client_id,
        transaction_type=transaction_type,
        amount_vnd=amount_vnd,
        currency="VND",
        seller_destination_ref=destination.account_ref,
    )
    session.add(escrow)
    state_machine.apply(session, escrow, "B1", actor_type=actor_type,
                        actor_id=actor_id or buyer.id,
                        details={"amount_vnd": amount_vnd, "transaction_type": transaction_type,
                                 "created_via": escrow.created_via})
    repository.add(session, EscrowTerms(escrow_id=escrow.id,
                                        deliverable_description=deliverable,
                                        acceptance_criteria=criteria))
    policy.capture_snapshot(session, escrow.id)
    notifications.create(session, recipient_id=seller.id, escrow_id=escrow.id,
                         type="ESCROW_CREATED",
                         message=f"New escrow {escrow.reference} awaits your acceptance.")
    return escrow


# ----------------------------------------------------------------------------- S1 respond

def respond_to_terms(session: Session, escrow_id: uuid.UUID, principal: HumanPrincipal,
                     decision: str, reason: str | None) -> Escrow:
    escrow = repository.get_for_update(session, escrow_id)
    role = party_role(escrow, principal.user_id)
    if role != actions.SELLER:
        raise Forbidden("Only the Seller can respond to the escrow terms", code="NOT_SELLER")
    if not actions.can_respond_to_terms(escrow, role):
        raise Conflict("INVALID_STATE", f"Terms can no longer be answered ({escrow.state})")
    if decision == "ACCEPT":
        terms = repository.terms_of(session, escrow.id)
        assert terms is not None
        terms.locked_at = clock.now()
        state_machine.apply(session, escrow, "S1_ACCEPT", actor_type="USER",
                            actor_id=principal.user_id)
        message = f"The Seller accepted escrow {escrow.reference}; you can now fund it."
    else:
        if not reason or not reason.strip():
            raise ValidationFailed("A reason is required to reject the terms",
                                   code="REASON_REQUIRED",
                                   errors=[{"field": "reason", "message": "required"}])
        state_machine.apply(session, escrow, "S1_REJECT", actor_type="USER",
                            actor_id=principal.user_id, reason=reason, cancelled_by="SELLER",
                            details={"cancellation": "SELLER_REJECTED"})
        message = f"The Seller rejected escrow {escrow.reference}."
    notifications.create(session, recipient_id=escrow.buyer_id, escrow_id=escrow.id,
                         type="ESCROW_STATE_CHANGED", message=message)
    return escrow


# ----------------------------------------------------------------------------- B2 cancel

def cancel(session: Session, escrow_id: uuid.UUID, principal: HumanPrincipal,
           reason: str) -> Escrow:
    escrow = repository.get_for_update(session, escrow_id)
    role = party_role(escrow, principal.user_id)
    if role != actions.BUYER:
        raise Forbidden("Only the Buyer can cancel an escrow", code="NOT_BUYER")
    if escrow.state == "CANCELLED":
        return escrow  # B2-AC3: repeated cancellation returns the existing result
    if not actions.can_cancel(escrow, role):
        if escrow.state == "FUNDING_PENDING":
            raise Conflict("FUNDING_UNRESOLVED",
                           "Funding is in progress or its result is unknown")
        raise Conflict("INVALID_STATE", f"Escrow cannot be cancelled ({escrow.state})")
    if not reason or not reason.strip():
        raise ValidationFailed("A cancellation reason is required", code="REASON_REQUIRED")
    state_machine.apply(session, escrow, "B2", actor_type="USER", actor_id=principal.user_id,
                        reason=reason, cancelled_by="BUYER",
                        details={"cancellation": "BUYER_CANCELLED"})
    notifications.create(session, recipient_id=escrow.seller_id, escrow_id=escrow.id,
                         type="ESCROW_STATE_CHANGED",
                         message=f"The Buyer cancelled escrow {escrow.reference}.")
    return escrow


# ----------------------------------------------------------------------------- B4 release

def confirm_release(session: Session, escrow_id: uuid.UUID,
                    principal: HumanPrincipal) -> tuple[Escrow, uuid.UUID]:
    """B4: Buyer accepts delivery; reserve the full release and invoke P2 (after commit)."""
    escrow = repository.get_for_update(session, escrow_id)
    role = party_role(escrow, principal.user_id)
    if role != actions.BUYER:
        raise Forbidden("Only the Buyer can confirm acceptance", code="NOT_BUYER")
    ctx = action_context(session, escrow)
    if escrow.state != "DELIVERED":
        raise state_conflict(escrow, "Release")
    blocked = actions.blocking_conflict(escrow, ctx)
    if blocked:
        raise blocked
    if not ctx.evidence_ok:  # AS-10 re-verification of the stored delivery
        raise Conflict("EVIDENCE_NOT_SATISFIED",
                       "The recorded delivery does not satisfy the evidence policy")
    attempt = payments.reserve_release(session, escrow, trigger="B4", actor_type="USER",
                                       actor_id=principal.user_id)
    state_machine.apply(session, escrow, "B4", actor_type="USER", actor_id=principal.user_id,
                        details={"attempt": attempt.reference})
    notifications.create(session, recipient_id=escrow.seller_id, escrow_id=escrow.id,
                         type="ESCROW_STATE_CHANGED",
                         message=f"The Buyer accepted delivery for {escrow.reference}; "
                                 "release is being executed (simulated).")
    return escrow, attempt.id


# ----------------------------------------------------------------------------- B3 fund

def fund(session: Session, escrow_id: uuid.UUID, principal: HumanPrincipal, provider: str,
         terms_confirmed: bool) -> tuple[Escrow, uuid.UUID]:
    """B3: create one FUNDING attempt and move to FUNDING_PENDING. Never sets HELD (P1 does).

    Returns the escrow and the attempt id; the caller dispatches after commit.
    """
    escrow = repository.get_for_update(session, escrow_id)
    role = party_role(escrow, principal.user_id)
    if role != actions.BUYER:
        raise Forbidden("Only the Buyer can fund the escrow", code="NOT_BUYER")
    if not actions.can_fund(escrow, role, _action_context(session, escrow)):
        if escrow.state == "FUNDING_PENDING":
            raise Conflict("ATTEMPT_ACTIVE", "A funding attempt is already unresolved")
        raise Conflict("INVALID_STATE", f"Escrow cannot be funded ({escrow.state})")
    if terms_confirmed is not True:
        raise ValidationFailed("The Buyer must confirm the escrow terms before funding",
                               code="TERMS_NOT_CONFIRMED")
    if provider not in ("BANK", "GATEWAY"):
        raise ValidationFailed("provider must be BANK or GATEWAY", code="INVALID_PROVIDER")
    counterparty = None
    if provider == "BANK":
        dest = users.payout_destination(session, escrow.buyer_id)
        counterparty = dest.account_ref if dest else None
    attempt = payments.create_attempt(
        session, escrow=escrow, kind="FUNDING", provider=provider,
        counterparty_ref=counterparty, trigger="B3", actor_type="USER",
        actor_id=principal.user_id,
    )
    state_machine.apply(session, escrow, "B3", actor_type="USER", actor_id=principal.user_id,
                        details={"provider": provider, "attempt": attempt.reference})
    return escrow, attempt.id


def dispatch_attempt(session: Session, attempt_id: uuid.UUID) -> None:
    """Send a committed attempt to its provider (outside the command transaction)."""
    payments.dispatch_after_commit(session, attempt_id)


# ----------------------------------------------------------------------------- P1/P2/P3 hooks
# Called ONLY by payments.confirmation, which already holds the escrow row lock.

RESULT_STATE = {"FUNDING": "FUNDING_PENDING", "RELEASE": "RELEASE_PENDING",
                "REFUND": "REFUND_PENDING"}


def lock_escrow(session: Session, escrow_id: uuid.UUID) -> Escrow:
    return repository.get_for_update(session, escrow_id)


def payment_result_allowed(escrow: Escrow, kind: str) -> bool:
    """A final provider result for ``kind`` may only be applied in the matching state."""
    return escrow.state == RESULT_STATE[kind]


def record_funding_confirmed(session: Session, escrow: Escrow, *, provider: str,
                             source_ref: str) -> None:
    """T7: provider-confirmed receipt — retain the original source (AS-13) and hold."""
    escrow.funding_provider = provider
    escrow.funding_source_ref = source_ref
    state_machine.apply(session, escrow, "P1_SUCCEEDED", actor_type="PROVIDER",
                        actor_id=provider, details={"funding_provider": provider})
    for recipient in (escrow.buyer_id, escrow.seller_id):
        notifications.create(session, recipient_id=recipient, escrow_id=escrow.id,
                             type="ESCROW_STATE_CHANGED",
                             message=f"Funds for escrow {escrow.reference} are now held "
                                     "(simulated).")


def record_funding_failed(session: Session, escrow: Escrow, *, provider: str) -> None:
    """T8: provider-confirmed failure with no receipt — the Buyer may fund again or cancel."""
    state_machine.apply(session, escrow, "P1_FAILED", actor_type="PROVIDER", actor_id=provider)
    notifications.create(session, recipient_id=escrow.buyer_id, escrow_id=escrow.id,
                         type="ESCROW_STATE_CHANGED",
                         message=f"Funding for escrow {escrow.reference} failed; no money was "
                                 "taken. You may try again or cancel.")


def record_payout_confirmed(session: Session, escrow: Escrow, kind: str, *,
                            provider: str) -> None:
    """T14/T15: provider-confirmed release or refund."""
    trigger = "P2_SUCCEEDED" if kind == "RELEASE" else "P3_SUCCEEDED"
    state_machine.apply(session, escrow, trigger, actor_type="PROVIDER", actor_id=provider)
    word = "released to the Seller" if kind == "RELEASE" else "refunded to the original source"
    for recipient in (escrow.buyer_id, escrow.seller_id):
        notifications.create(session, recipient_id=recipient, escrow_id=escrow.id,
                             type="ESCROW_STATE_CHANGED",
                             message=f"Escrow {escrow.reference}: funds {word} (simulated).")


# ----------------------------------------------------------------------------- U4.API support

def merchant_page(session: Session, merchant_client_id: uuid.UUID, *, cursor: str | None,
                  limit: int) -> tuple[list[Escrow], str | None]:
    """Escrows a Merchant client created (ownership = merchant_client_id), newest first."""
    try:
        return repository.list_page(session, merchant_client_id=merchant_client_id,
                                    cursor=cursor, limit=limit)
    except OperationalError as exc:
        raise _unavailable(exc) from exc


def by_reference_or_unavailable(session: Session, reference: str) -> Escrow | None:
    try:
        return repository.get_by_reference(session, reference)
    except OperationalError as exc:
        raise _unavailable(exc) from exc


# ----------------------------------------------------------------------------- A3 support

def by_reference(session: Session, reference: str) -> Escrow | None:
    return repository.get_by_reference(session, reference)


def state_totals(session: Session, *, created_from, created_to,
                 transaction_type: str | None) -> dict[str, tuple[int, int]]:
    """Read-only aggregate for analytics; DB failure -> 503 (never fabricated numbers)."""
    try:
        return repository.state_totals(session, created_from=created_from,
                                       created_to=created_to,
                                       transaction_type=transaction_type)
    except OperationalError as exc:
        raise _unavailable(exc) from exc


# ----------------------------------------------------------------------------- U4 views

def _party(session: Session, user_id: uuid.UUID) -> dict[str, Any]:
    user = users.get(session, user_id)
    return {"id": user_id, "display_name": user.display_name if user else ""}


def summary(session: Session, escrow: Escrow, user_id: uuid.UUID) -> dict[str, Any]:
    role = party_role(escrow, user_id)
    counterparty = escrow.seller_id if role == actions.BUYER else escrow.buyer_id
    ctx = _action_context(session, escrow)
    return {
        "id": escrow.id,
        "reference": escrow.reference,
        "my_role": role,
        "counterparty": _party(session, counterparty),
        "transaction_type": escrow.transaction_type,
        "amount_vnd": escrow.amount_vnd,
        "state": escrow.state,
        "has_open_dispute": ctx.has_open_dispute,
        "has_pending_refund_proposal": ctx.pending_proposal_by is not None,
        "allowed_actions": actions.allowed_actions(escrow, role, ctx),
        "updated_at": escrow.updated_at,
    }


def detail(session: Session, escrow: Escrow, user_id: uuid.UUID) -> dict[str, Any]:
    terms = repository.terms_of(session, escrow.id)
    snapshot = policy.snapshot_for(session, escrow.id)
    ctx = _action_context(session, escrow)
    role = party_role(escrow, user_id)
    return {
        **summary(session, escrow, user_id),
        "buyer": _party(session, escrow.buyer_id),
        "seller": _party(session, escrow.seller_id),
        "deliverable_description": terms.deliverable_description if terms else "",
        "acceptance_criteria": terms.acceptance_criteria if terms else "",
        "terms_locked_at": terms.locked_at if terms else None,
        "policy_snapshot": {
            "version": policy.version_number(session, snapshot.policy_version_id),
            "evidence_required": policy.evidence_required(snapshot, escrow.transaction_type),
        } if snapshot else None,
        "funding_provider": escrow.funding_provider,
        "payment_status": payments.summary_for_escrow(session, escrow.id, escrow.reference),
        "delivery": delivery_queries.delivery_out(session, escrow.id),
        "refund_proposal": refund_queries.latest_out(session, escrow.id),
        "dispute": dispute_queries.summary_out(session, escrow.id),
        "allowed_actions": actions.allowed_actions(escrow, role, ctx),
        "simulated": True,
    }


def view(session: Session, escrow_id: uuid.UUID, principal: HumanPrincipal) -> dict[str, Any]:
    escrow = load_visible(session, escrow_id, principal, "escrow.view")
    try:
        return detail(session, escrow, principal.user_id)
    except OperationalError as exc:
        raise _unavailable(exc) from exc


def list_for(session: Session, principal: HumanPrincipal, *, role: str | None,
             state: str | None, cursor: str | None, limit: int) -> dict[str, Any]:
    try:
        rows, next_cursor = repository.list_page(
            session, party_user_id=principal.user_id, role=role, state=state, cursor=cursor,
            limit=limit,
        )
        return {"items": [summary(session, e, principal.user_id) for e in rows],
                "next_cursor": next_cursor}
    except OperationalError as exc:
        raise _unavailable(exc) from exc
