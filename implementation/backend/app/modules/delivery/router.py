"""S2 endpoint: ``POST /escrows/{id}/delivery`` (multipart)."""

import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.idempotency import IdempotencyContext, require_idempotency_key, run_idempotent
from app.core.principals import HumanPrincipal
from app.db import get_session
from app.modules.auth.deps import require_participant_user
from app.modules.delivery import service
from app.modules.escrow.schemas import EscrowDetail

router = APIRouter(prefix="/escrows", tags=["escrows"])


def read_uploads(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    """Read at most limit+1 bytes per file so oversize uploads are detected cheaply."""
    limit = get_settings().evidence_max_file_bytes
    return [(f.filename or "file", f.file.read(limit + 1)) for f in files]


@router.post("/{escrow_id}/delivery", response_model=EscrowDetail)
def record_delivery(
    escrow_id: uuid.UUID,
    explanation: str = Form(..., max_length=4000),
    files: list[UploadFile] = File(default=[]),
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> JSONResponse:
    service.load_visible(session, escrow_id, principal)
    description, validated = service.validate_upload(explanation, read_uploads(files))

    def operation():
        escrow = service.record_delivery(session, escrow_id, principal, description, validated)
        body = EscrowDetail.model_validate(
            service.escrow_detail(session, escrow, principal.user_id)).model_dump(mode="json")
        return 200, body, escrow.id

    ctx = IdempotencyContext.build(
        "USER", principal.user_id, "escrow.delivery", key,
        {"escrow_id": str(escrow_id), "explanation": description,
         "files": [f.sha256 for f in validated]})
    return run_idempotent(session, ctx, operation).to_response()
