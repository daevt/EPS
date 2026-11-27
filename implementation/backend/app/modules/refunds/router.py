"""U7/U8 endpoints (T099; contracts/openapi.yaml `refunds`)."""

import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.idempotency import IdempotencyContext, require_idempotency_key, run_idempotent
from app.core.principals import HumanPrincipal
from app.db import get_session
from app.modules.auth.deps import require_participant_user
from app.modules.escrow.schemas import EscrowDetail
from app.modules.refunds import service
from app.modules.refunds.schemas import (
    ProposeRefundRequest,
    RefundProposalOut,
    RespondRefundRequest,
)

router = APIRouter(prefix="/escrows/{escrow_id}/refund-proposals", tags=["refunds"])


def _ctx(principal, scope, key, payload) -> IdempotencyContext:
    return IdempotencyContext.build("USER", principal.user_id, scope, key, payload)


def _proposal_json(proposal) -> dict:
    return RefundProposalOut.model_validate(service.proposal_json(proposal)).model_dump(
        mode="json")


@router.post("", status_code=201, response_model=RefundProposalOut)
def propose_refund(
    escrow_id: uuid.UUID,
    body: ProposeRefundRequest,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> JSONResponse:
    service.load_visible(session, escrow_id, principal, "refund.propose")

    def operation():
        proposal = service.propose(session, escrow_id, principal, body.reason)
        return 201, _proposal_json(proposal), proposal.id

    ctx = _ctx(principal, "refund.propose", key, {"escrow_id": str(escrow_id),
                                                  **body.model_dump()})
    return run_idempotent(session, ctx, operation).to_response()


@router.post("/{proposal_id}/withdraw", response_model=RefundProposalOut)
def withdraw_refund(
    escrow_id: uuid.UUID,
    proposal_id: uuid.UUID,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> JSONResponse:
    service.load_visible(session, escrow_id, principal, "refund.withdraw")

    def operation():
        proposal = service.withdraw(session, escrow_id, proposal_id, principal)
        return 200, _proposal_json(proposal), proposal.id

    ctx = _ctx(principal, "refund.withdraw", key,
               {"escrow_id": str(escrow_id), "proposal_id": str(proposal_id)})
    return run_idempotent(session, ctx, operation).to_response()


@router.post("/{proposal_id}/response", response_model=EscrowDetail)
def respond_to_refund(
    escrow_id: uuid.UUID,
    proposal_id: uuid.UUID,
    body: RespondRefundRequest,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> JSONResponse:
    """200 on REJECT; 202 on ACCEPT (refund reserved, P3 dispatched after commit)."""
    service.load_visible(session, escrow_id, principal, "refund.respond")
    created: dict[str, uuid.UUID] = {}

    def operation():
        escrow, attempt_id = service.respond(session, escrow_id, proposal_id, principal,
                                             body.decision)
        if attempt_id:
            created["attempt_id"] = attempt_id
        detail = EscrowDetail.model_validate(
            service.escrow_detail(session, escrow, principal.user_id)).model_dump(mode="json")
        return (202 if attempt_id else 200), detail, escrow.id

    ctx = _ctx(principal, "refund.respond", key,
               {"escrow_id": str(escrow_id), "proposal_id": str(proposal_id),
                **body.model_dump()})
    result = run_idempotent(session, ctx, operation)
    if not result.replayed and "attempt_id" in created:
        service.dispatch_attempt(session, created["attempt_id"])
    return result.to_response()
