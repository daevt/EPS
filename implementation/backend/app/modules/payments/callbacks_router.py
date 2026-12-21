"""Provider callbacks: P1/P2/P3 entry point (T074).

Every message is recorded; only authenticated, matched results are applied (through the
central confirmation service). Bad signatures are recorded, flagged, and answered 401.
"""

from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.errors import problem
from app.db import get_session
from app.modules.payments import confirmation
from app.modules.payments.providers import registry

router = APIRouter(prefix="/provider-callbacks", tags=["provider-callbacks"])


def _handle(session: Session, provider: str, headers: dict[str, str], raw: bytes) -> str:
    result = registry.get_adapter(provider).verify_callback(headers, raw)
    return confirmation.apply(session, result)


@router.post("/{provider}")
async def provider_callback(
    provider: Literal["bank", "gateway"],
    request: Request,
    session: Session = Depends(get_session),
) -> JSONResponse:
    raw = await request.body()
    outcome = await run_in_threadpool(_handle, session, provider.upper(),
                                      dict(request.headers), raw)
    if outcome == confirmation.UNAUTHENTICATED:
        return problem(401, "PROVIDER_SIGNATURE_INVALID",
                       "Provider message could not be authenticated")
    return JSONResponse({"received": True, "outcome": outcome})
