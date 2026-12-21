"""Simulated provider API: instructions and authoritative status (T063).

Bank supports FUNDING, RELEASE, REFUND; Gateway supports FUNDING, REFUND.
"""

import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from mock_providers.db import get_db
from mock_providers.models import Instruction, ProviderSettings, VoidedReference
from mock_providers.signing import body_bytes, signed_headers

router = APIRouter()

SUPPORTED = {"BANK": {"FUNDING", "RELEASE", "REFUND"}, "GATEWAY": {"FUNDING", "REFUND"}}
PATH_TO_PROVIDER = {"bank": "BANK", "gateway": "GATEWAY"}


class InstructionIn(BaseModel):
    eps_reference: str = Field(min_length=1, max_length=128)
    kind: Literal["FUNDING", "RELEASE", "REFUND"]
    amount_vnd: int = Field(gt=0)
    currency: str
    counterparty_ref: str | None = None
    callback_url: str


def dispatch_mode(db: Session, provider: str) -> str:
    row = db.get(ProviderSettings, provider)
    return row.dispatch_mode if row else "NORMAL"


def result_payload(ins: Instruction, status: str | None = None) -> dict:
    status = status or ins.status
    return {
        "eps_reference": ins.eps_reference,
        "provider_ref": ins.provider_ref,
        "kind": ins.kind,
        "status": status,
        "amount_vnd": ins.amount_vnd,
        "currency": ins.currency,
        "counterparty_ref": ins.counterparty_ref,
        "source_ref": ins.source_ref if (ins.kind == "FUNDING" and status == "SUCCEEDED")
        else None,
        "failure_code": "SIMULATED_FAILURE" if status == "FAILED" else None,
    }


def _provider(path: str) -> str:
    provider = PATH_TO_PROVIDER.get(path)
    if provider is None:
        raise _not_found_route()
    return provider


def _not_found_route():
    from fastapi import HTTPException

    return HTTPException(status_code=404, detail="unknown provider")


@router.post("/{provider_path}/instructions", status_code=202)
def receive_instruction(provider_path: str, body: InstructionIn, request: Request,
                        db: Session = Depends(get_db)) -> JSONResponse:
    provider = _provider(provider_path)
    if body.kind not in SUPPORTED[provider]:
        return JSONResponse({"code": "UNSUPPORTED_KIND"}, status_code=422)
    if db.get(VoidedReference, (provider, body.eps_reference)) is not None:
        return JSONResponse({"code": "REFERENCE_VOIDED"}, status_code=409)

    ins = db.execute(select(Instruction).where(
        Instruction.provider == provider, Instruction.eps_reference == body.eps_reference)
    ).scalar_one_or_none()
    if ins is None:  # idempotent on eps_reference
        prefix = "BANK" if provider == "BANK" else "GW"
        source = None
        if body.kind == "FUNDING":
            source = (body.counterparty_ref if provider == "BANK"
                      else "SIM-GW-TOK-" + secrets.token_hex(8))
        ins = Instruction(provider=provider, eps_reference=body.eps_reference,
                          provider_ref=f"{prefix}-{secrets.token_hex(6).upper()}",
                          kind=body.kind, amount_vnd=body.amount_vnd, currency=body.currency,
                          counterparty_ref=body.counterparty_ref, callback_url=body.callback_url,
                          status="PENDING", source_ref=source)
        db.add(ins)
        db.commit()

    if dispatch_mode(db, provider) == "TIMEOUT":
        # The instruction IS recorded; the reply is delayed beyond EPS's timeout, so EPS
        # cannot know whether it was received (UNKNOWN on the EPS side).
        time.sleep(request.app.state.settings.TIMEOUT_MODE_DELAY_SECONDS)
    return JSONResponse({"provider_ref": ins.provider_ref, "status": ins.status},
                        status_code=202)


@router.get("/{provider_path}/instructions/{eps_reference}")
def query_instruction(provider_path: str, eps_reference: str, request: Request,
                      db: Session = Depends(get_db)) -> Response:
    provider = _provider(provider_path)
    secret = request.app.state.settings.secret_for(provider)
    ins = db.execute(select(Instruction).where(
        Instruction.provider == provider, Instruction.eps_reference == eps_reference)
    ).scalar_one_or_none()
    if ins is None:
        # Authoritative "never received": void the reference so it can never execute later.
        if db.get(VoidedReference, (provider, eps_reference)) is None:
            db.add(VoidedReference(provider=provider, eps_reference=eps_reference))
            db.commit()
        payload = {"eps_reference": eps_reference, "status": "NOT_FOUND"}
        body = body_bytes(payload)
        return Response(body, status_code=404, headers=signed_headers(secret, body))
    body = body_bytes(result_payload(ins))
    return Response(body, status_code=200, headers=signed_headers(secret, body))
