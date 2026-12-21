"""Signed callbacks from the simulated providers to EPS (T064)."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from mock_providers.config import MockSettings
from mock_providers.models import Instruction, SentCallback
from mock_providers.signing import body_bytes, signed_headers


def send(db: Session, settings: MockSettings, client: Any, ins: Instruction,
         payload: dict[str, Any], *, action: str, message_id: str | None = None,
         secret: str | None = None) -> dict[str, Any]:
    """POST a signed callback and log it. Returns the message id and EPS status code."""
    message_id = message_id or str(uuid.uuid4())
    body = body_bytes(payload)
    headers = signed_headers(secret or settings.secret_for(ins.provider), body, message_id)
    status_code: int | None = None
    error: str | None = None
    response_body: Any = None
    try:
        resp = client.post(ins.callback_url, content=body, headers=headers)
        status_code = resp.status_code
        try:
            response_body = resp.json()
        except ValueError:
            response_body = None
    except Exception as exc:  # EPS unreachable: logged, provider state unchanged  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
    db.add(SentCallback(instruction_id=ins.id, message_id=message_id, action=action,
                        payload=payload, status_code=status_code, error=error))
    if action not in ("mismatch", "wrong-secret"):
        ins.last_payload = payload
        ins.last_message_id = message_id
    db.commit()
    return {"message_id": message_id, "status_code": status_code, "error": error,
            "response": response_body}
