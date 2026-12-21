"""Merchant API: B1.API and U4.API (T130). HTTP Basic client credentials only
(security scheme ``merchantBasic``); human session cookies are never accepted here."""

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.idempotency import IdempotencyContext, require_idempotency_key, run_idempotent
from app.core.principals import MerchantPrincipal
from app.db import get_session
from app.modules.merchant import service
from app.modules.merchant.deps import current_merchant
from app.modules.merchant.schemas import MerchantCreateEscrowRequest, MerchantEscrowStatus

router = APIRouter(prefix="/merchant", tags=["merchant"])
NEXT_CURSOR_HEADER = "X-Next-Cursor"


@router.post("/escrows", status_code=201, response_model=MerchantEscrowStatus)
def create_escrow(
    body: MerchantCreateEscrowRequest,
    key: str = Depends(require_idempotency_key),
    principal: MerchantPrincipal = Depends(current_merchant),
    session: Session = Depends(get_session),
) -> JSONResponse:
    """B1.API: escrow for the client's bound Seller, saved AWAITING_SELLER."""

    def operation():
        escrow = service.create(
            session, principal, buyer_login=body.buyer_login_identifier,
            seller_login=body.seller_login_identifier,
            transaction_type=body.transaction_type, amount_vnd=body.amount_vnd,
            deliverable_description=body.deliverable_description,
            acceptance_criteria=body.acceptance_criteria)
        out = MerchantEscrowStatus.model_validate(service.created_status(session, escrow))
        return 201, out.model_dump(mode="json"), escrow.id

    ctx = IdempotencyContext.build("MERCHANT", service.client_pk(principal),
                                   "merchant.escrow.create", key, body.model_dump())
    return run_idempotent(session, ctx, operation).to_response()


@router.get("/escrows", response_model=list[MerchantEscrowStatus])
def list_escrows(
    response: Response,
    cursor: str | None = Query(default=None, max_length=256),
    limit: int = Query(default=20, ge=1, le=100),
    principal: MerchantPrincipal = Depends(current_merchant),
    session: Session = Depends(get_session),
) -> list[MerchantEscrowStatus]:
    """U4.API list: only escrows this client created, newest first. The next page cursor
    (if any) is returned in the ``X-Next-Cursor`` header."""
    items, next_cursor = service.list_own(session, principal, cursor=cursor, limit=limit)
    if next_cursor:
        response.headers[NEXT_CURSOR_HEADER] = next_cursor
    return [MerchantEscrowStatus.model_validate(i) for i in items]


@router.get("/escrows/{reference}", response_model=MerchantEscrowStatus)
def get_escrow(
    reference: str,
    principal: MerchantPrincipal = Depends(current_merchant),
    session: Session = Depends(get_session),
) -> MerchantEscrowStatus:
    """U4.API: read-only; never initiates payment or participant actions."""
    return MerchantEscrowStatus.model_validate(service.get_own(session, principal, reference))
