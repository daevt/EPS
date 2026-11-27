"""Merchant API use cases: B1.API create and U4.API view/track (T128, T129).

Rules (spec FR-060–FR-062, UQ-10, B1.API-AC1…AC6, U4.API-AC1…AC5):
* A Merchant client creates escrows ONLY for its bound Seller, through the SAME B1 rules
  (``escrow.service.create_escrow``); the escrow records the client as owner.
* It reads ONLY escrows it created. Escrows its bound Seller joined outside the API are
  invisible to it. Another client's or an unknown reference -> 404 (no disclosure).
* Responses are deliberately minimal: reference, state, type, amount, pending query
  reference, timestamps. No evidence, dispute, audit or personal data.
* Merchant calls never move money or act for a participant: the Seller still performs S1
  and the Buyer B3/B4 with human MFA. Reads never write anything.
"""

import uuid
from typing import Any

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.authorization import assert_escrow_visible
from app.core.errors import Forbidden, NotFound, Unavailable, ValidationFailed
from app.core.principals import MerchantPrincipal
from app.modules.escrow import service as escrow_service
from app.modules.payments import service as payments
from app.modules.users import service as users


def status_out(session: Session, escrow) -> dict[str, Any]:
    """MerchantEscrowStatus: the ONLY shape a Merchant ever receives (UQ-10)."""
    payment = payments.summary_for_escrow(session, escrow.id, escrow.reference)
    pending_ref = (payment["current_attempt"]["reference"]
                   if payment["is_pending"] and payment["current_attempt"] else None)
    return {
        "reference": escrow.reference,
        "state": escrow.state,
        "transaction_type": escrow.transaction_type,
        "amount_vnd": escrow.amount_vnd,
        "pending_query_reference": pending_ref,
        "created_at": escrow.created_at,
        "updated_at": escrow.updated_at,
        "simulated": True,
    }


# ----------------------------------------------------------------------------- B1.API

def create(session: Session, principal: MerchantPrincipal, *, buyer_login: str,
           seller_login: str | None, transaction_type: str, amount_vnd: int,
           deliverable_description: str, acceptance_criteria: str):
    """Runs inside the caller's (idempotent) transaction."""
    bound_seller = users.get(session, principal.bound_seller_id)  # FK: always exists
    if seller_login is not None:
        named = users.get_by_login(session, seller_login.strip())
        if named is None or named.id != principal.bound_seller_id:
            raise Forbidden("A Merchant client may only create escrows for its bound Seller",
                            code="SELLER_NOT_BOUND")
    buyer = users.get_by_login(session, (buyer_login or "").strip())
    if buyer is None:
        raise ValidationFailed("Buyer must be an existing active account", code="UNKNOWN_BUYER",
                               errors=[{"field": "buyer_login_identifier",
                                        "message": "unknown account"}])
    return escrow_service.create_escrow(
        session, buyer_id=buyer.id, seller_login=bound_seller.login_identifier,
        transaction_type=transaction_type, amount_vnd=amount_vnd,
        deliverable_description=deliverable_description,
        acceptance_criteria=acceptance_criteria, actor_type="MERCHANT",
        actor_id=principal.merchant_client_pk,
        merchant_client_id=principal.merchant_client_pk)


# ----------------------------------------------------------------------------- U4.API

def _unavailable(exc: Exception) -> Unavailable:
    return Unavailable("Escrow status is temporarily unavailable",
                       code="TEMPORARILY_UNAVAILABLE")


def get_own(session: Session, principal: MerchantPrincipal, reference: str) -> dict[str, Any]:
    escrow = escrow_service.by_reference_or_unavailable(session, reference)
    if escrow is None:
        raise NotFound("Escrow not found")
    assert_escrow_visible(session, escrow, principal, "merchant.escrow.view")  # 404 + audit
    try:
        return status_out(session, escrow)
    except OperationalError as exc:
        raise _unavailable(exc) from exc


def list_own(session: Session, principal: MerchantPrincipal, *, cursor: str | None,
             limit: int) -> tuple[list[dict[str, Any]], str | None]:
    rows, next_cursor = escrow_service.merchant_page(
        session, principal.merchant_client_pk, cursor=cursor, limit=limit)
    try:
        return [status_out(session, e) for e in rows], next_cursor
    except OperationalError as exc:
        raise _unavailable(exc) from exc


def created_status(session: Session, escrow) -> dict[str, Any]:
    return status_out(session, escrow)


def client_pk(principal: MerchantPrincipal) -> uuid.UUID:
    return principal.merchant_client_pk
