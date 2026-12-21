"""Tester control API for the Simulated Provider Console (T065, spec FR-031).

Not part of EPS and not reachable through EPS routes.
"""

import secrets
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from mock_providers import callback_sender
from mock_providers.db import get_db
from mock_providers.models import Instruction, ProviderSettings
from mock_providers.provider_router import result_payload

router = APIRouter(prefix="/control", tags=["control"])
OPPOSITE = {"SUCCEEDED": "FAILED", "FAILED": "SUCCEEDED"}


class DispatchModeIn(BaseModel):
    mode: Literal["NORMAL", "TIMEOUT"]


def _instruction_out(ins: Instruction) -> dict:
    return {
        "id": str(ins.id), "provider": ins.provider, "eps_reference": ins.eps_reference,
        "provider_ref": ins.provider_ref, "kind": ins.kind, "amount_vnd": ins.amount_vnd,
        "currency": ins.currency, "counterparty_ref": ins.counterparty_ref,
        "status": ins.status, "has_held_callback": ins.held_callback is not None,
        "created_at": ins.created_at.isoformat() if ins.created_at else None,
    }


def _load(db: Session, instruction_id: uuid.UUID) -> Instruction:
    ins = db.get(Instruction, instruction_id)
    if ins is None:
        raise HTTPException(404, "instruction not found")
    return ins


def _send(request: Request, db: Session, ins: Instruction, payload: dict, action: str,
          message_id: str | None = None, secret: str | None = None) -> dict:
    return callback_sender.send(db, request.app.state.settings, request.app.state.callback_client,
                                ins, payload, action=action, message_id=message_id,
                                secret=secret)


@router.get("/instructions")
def list_instructions(provider: str | None = None, status: str | None = None,
                      db: Session = Depends(get_db)) -> list[dict]:
    stmt = select(Instruction).order_by(Instruction.created_at.desc())
    if provider:
        stmt = stmt.where(Instruction.provider == provider.upper())
    if status:
        stmt = stmt.where(Instruction.status == status.upper())
    return [_instruction_out(i) for i in db.execute(stmt).scalars()]


@router.get("/providers")
def list_providers(db: Session = Depends(get_db)) -> list[dict]:
    """Current dispatch mode per simulated provider (NORMAL unless set)."""
    modes = {row.provider: row.dispatch_mode for row in db.execute(
        select(ProviderSettings)).scalars()}
    return [{"provider": p, "dispatch_mode": modes.get(p, "NORMAL")} for p in ("BANK", "GATEWAY")]


@router.put("/providers/{provider}/dispatch-mode")
def set_dispatch_mode(provider: str, body: DispatchModeIn, db: Session = Depends(get_db)):
    provider = provider.upper()
    if provider not in ("BANK", "GATEWAY"):
        raise HTTPException(404, "unknown provider")
    row = db.get(ProviderSettings, provider) or ProviderSettings(provider=provider)
    row.dispatch_mode = body.mode
    db.add(row)
    db.commit()
    return {"provider": provider, "dispatch_mode": body.mode}


def _finalize(request: Request, db: Session, instruction_id: uuid.UUID, status: str,
              hold: bool) -> dict:
    ins = _load(db, instruction_id)
    if ins.status != "PENDING":
        raise HTTPException(409, f"instruction already {ins.status}")
    ins.status = status
    payload = result_payload(ins)
    if hold:
        ins.held_callback = payload
        db.commit()
        return {"instruction": _instruction_out(ins), "callback": None, "held": True}
    db.commit()
    return {"instruction": _instruction_out(ins),
            "callback": _send(request, db, ins, payload, status.lower())}


@router.post("/instructions/{instruction_id}/succeed")
def succeed(instruction_id: uuid.UUID, request: Request, hold: bool = False,
            db: Session = Depends(get_db)) -> dict:
    return _finalize(request, db, instruction_id, "SUCCEEDED", hold)


@router.post("/instructions/{instruction_id}/fail")
def fail(instruction_id: uuid.UUID, request: Request, hold: bool = False,
         db: Session = Depends(get_db)) -> dict:
    return _finalize(request, db, instruction_id, "FAILED", hold)


@router.post("/instructions/{instruction_id}/keep-pending")
def keep_pending(instruction_id: uuid.UUID, request: Request,
                 db: Session = Depends(get_db)) -> dict:
    ins = _load(db, instruction_id)
    if ins.status != "PENDING":
        raise HTTPException(409, f"instruction already {ins.status}")
    return {"instruction": _instruction_out(ins),
            "callback": _send(request, db, ins, result_payload(ins, "PENDING"), "pending")}


@router.post("/instructions/{instruction_id}/deliver-held")
def deliver_held(instruction_id: uuid.UUID, request: Request,
                 db: Session = Depends(get_db)) -> dict:
    ins = _load(db, instruction_id)
    if ins.held_callback is None:
        raise HTTPException(409, "no held callback")
    payload = ins.held_callback
    ins.held_callback = None
    db.commit()
    return {"instruction": _instruction_out(ins),
            "callback": _send(request, db, ins, payload, "deliver-held")}


def _last(ins: Instruction) -> dict:
    if ins.last_payload is None:
        raise HTTPException(409, "no callback has been sent yet")
    return ins.last_payload


@router.post("/instructions/{instruction_id}/resend")
def resend(instruction_id: uuid.UUID, request: Request, db: Session = Depends(get_db)) -> dict:
    ins = _load(db, instruction_id)
    return {"instruction": _instruction_out(ins),
            "callback": _send(request, db, ins, _last(ins), "resend",
                              message_id=ins.last_message_id)}


@router.post("/instructions/{instruction_id}/resend-new-id")
def resend_new_id(instruction_id: uuid.UUID, request: Request,
                  db: Session = Depends(get_db)) -> dict:
    ins = _load(db, instruction_id)
    return {"instruction": _instruction_out(ins),
            "callback": _send(request, db, ins, _last(ins), "resend-new-id")}


@router.post("/instructions/{instruction_id}/send-mismatch")
def send_mismatch(instruction_id: uuid.UUID, request: Request,
                  db: Session = Depends(get_db)) -> dict:
    ins = _load(db, instruction_id)
    payload = {**result_payload(ins, "SUCCEEDED"), "amount_vnd": ins.amount_vnd + 1}
    if ins.kind == "FUNDING" and payload["source_ref"] is None:
        payload["source_ref"] = ins.source_ref
    return {"instruction": _instruction_out(ins),
            "callback": _send(request, db, ins, payload, "mismatch")}


@router.post("/instructions/{instruction_id}/send-contradiction")
def send_contradiction(instruction_id: uuid.UUID, request: Request,
                       db: Session = Depends(get_db)) -> dict:
    ins = _load(db, instruction_id)
    if ins.status not in OPPOSITE:
        raise HTTPException(409, "contradiction requires a final status")
    payload = result_payload(ins, OPPOSITE[ins.status])
    if ins.kind == "FUNDING" and payload["status"] == "SUCCEEDED":
        payload["source_ref"] = ins.source_ref
    return {"instruction": _instruction_out(ins),
            "callback": _send(request, db, ins, payload, "contradiction")}


@router.post("/instructions/{instruction_id}/send-wrong-signature")
def send_wrong_signature(instruction_id: uuid.UUID, request: Request,
                         db: Session = Depends(get_db)) -> dict:
    """Test hook: a callback signed with the wrong secret (must be quarantined by EPS)."""
    ins = _load(db, instruction_id)
    payload = result_payload(ins, "SUCCEEDED")
    return {"instruction": _instruction_out(ins),
            "callback": _send(request, db, ins, payload, "wrong-secret",
                              secret=secrets.token_hex(16))}
