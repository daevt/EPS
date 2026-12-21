"""Escrow endpoints: U4 view/list, B1 create, S1 seller response, B2 cancel (T056)."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.idempotency import IdempotencyContext, require_idempotency_key, run_idempotent
from app.core.principals import HumanPrincipal
from app.db import get_session
from app.modules.auth.deps import require_participant_user
from app.modules.escrow import service
from app.modules.escrow.schemas import (
    CreateEscrowRequest,
    EscrowDetail,
    EscrowState,
    EscrowSummaryPage,
    FundRequest,
    ReasonRequest,
    SellerResponseRequest,
)

router = APIRouter(prefix="/escrows", tags=["escrows"])


def _detail_json(session: Session, escrow, user_id: uuid.UUID) -> dict:
    return EscrowDetail.model_validate(service.detail(session, escrow, user_id)).model_dump(
        mode="json")


def _ctx(principal: HumanPrincipal, scope: str, key: str, payload: dict) -> IdempotencyContext:
    return IdempotencyContext.build("USER", principal.user_id, scope, key, payload)


@router.get("", response_model=EscrowSummaryPage)
def list_escrows(
    role: Literal["BUYER", "SELLER"] | None = None,
    state: EscrowState | None = None,
    cursor: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> EscrowSummaryPage:
    return EscrowSummaryPage.model_validate(
        service.list_for(session, principal, role=role, state=state, cursor=cursor, limit=limit))


@router.post("", status_code=201, response_model=EscrowDetail)
def create_escrow(
    body: CreateEscrowRequest,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> JSONResponse:
    def operation():
        escrow = service.create_escrow(
            session, buyer_id=principal.user_id, seller_login=body.seller_login_identifier,
            transaction_type=body.transaction_type, amount_vnd=body.amount_vnd,
            deliverable_description=body.deliverable_description,
            acceptance_criteria=body.acceptance_criteria, actor_type="USER",
            actor_id=principal.user_id,
        )
        return 201, _detail_json(session, escrow, principal.user_id), escrow.id

    ctx = _ctx(principal, "escrow.create", key, body.model_dump())
    return run_idempotent(session, ctx, operation).to_response()


@router.get("/{escrow_id}", response_model=EscrowDetail)
def get_escrow(
    escrow_id: uuid.UUID,
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> EscrowDetail:
    return EscrowDetail.model_validate(service.view(session, escrow_id, principal))


@router.post("/{escrow_id}/seller-response", response_model=EscrowDetail)
def seller_response(
    escrow_id: uuid.UUID,
    body: SellerResponseRequest,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> JSONResponse:
    service.load_visible(session, escrow_id, principal, "escrow.seller_response")

    def operation():
        escrow = service.respond_to_terms(session, escrow_id, principal, body.decision,
                                          body.reason)
        return 200, _detail_json(session, escrow, principal.user_id), escrow.id

    ctx = _ctx(principal, "escrow.seller_response", key,
               {"escrow_id": str(escrow_id), **body.model_dump()})
    return run_idempotent(session, ctx, operation).to_response()


@router.post("/{escrow_id}/cancel", response_model=EscrowDetail)
def cancel_escrow(
    escrow_id: uuid.UUID,
    body: ReasonRequest,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> JSONResponse:
    service.load_visible(session, escrow_id, principal, "escrow.cancel")

    def operation():
        escrow = service.cancel(session, escrow_id, principal, body.reason)
        return 200, _detail_json(session, escrow, principal.user_id), escrow.id

    ctx = _ctx(principal, "escrow.cancel", key, {"escrow_id": str(escrow_id), **body.model_dump()})
    return run_idempotent(session, ctx, operation).to_response()


@router.post("/{escrow_id}/funding", status_code=202, response_model=EscrowDetail)
def fund_escrow(
    escrow_id: uuid.UUID,
    body: FundRequest,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> JSONResponse:
    """B3. Returns 202 FUNDING_PENDING; only a provider confirmation (P1) can make it HELD.

    The attempt is committed first, then dispatched outside the transaction. A replayed
    request returns the stored response and does not dispatch again.
    """
    service.load_visible(session, escrow_id, principal, "escrow.fund")
    created: dict[str, uuid.UUID] = {}

    def operation():
        escrow, attempt_id = service.fund(session, escrow_id, principal, body.provider,
                                          body.terms_confirmed)
        created["attempt_id"] = attempt_id
        return 202, _detail_json(session, escrow, principal.user_id), escrow.id

    ctx = _ctx(principal, "escrow.fund", key, {"escrow_id": str(escrow_id), **body.model_dump()})
    result = run_idempotent(session, ctx, operation)
    if not result.replayed and "attempt_id" in created:
        service.dispatch_attempt(session, created["attempt_id"])
    return result.to_response()


@router.post("/{escrow_id}/release", status_code=202, response_model=EscrowDetail)
def confirm_release(
    escrow_id: uuid.UUID,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> JSONResponse:
    """B4 (+ P2). 202 RELEASE_PENDING; RELEASED only after confirmed Bank settlement."""
    service.load_visible(session, escrow_id, principal, "escrow.release")
    created: dict[str, uuid.UUID] = {}

    def operation():
        escrow, attempt_id = service.confirm_release(session, escrow_id, principal)
        created["attempt_id"] = attempt_id
        return 202, _detail_json(session, escrow, principal.user_id), escrow.id

    ctx = _ctx(principal, "escrow.release", key, {"escrow_id": str(escrow_id)})
    result = run_idempotent(session, ctx, operation)
    if not result.replayed and "attempt_id" in created:
        service.dispatch_attempt(session, created["attempt_id"])
    return result.to_response()
