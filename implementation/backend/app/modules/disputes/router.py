"""U5/U6 endpoints and the participant dispute view (T108–T110)."""

import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.idempotency import IdempotencyContext, require_idempotency_key, run_idempotent
from app.core.principals import HumanPrincipal
from app.db import get_session
from app.modules.auth.deps import current_human, require_participant_user
from app.modules.disputes import service
from app.modules.disputes.schemas import DisputeEvidenceOut, DisputeOut

router = APIRouter(tags=["disputes"])


def _read_uploads(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    """Read at most limit+1 bytes per file so oversize uploads are detected cheaply."""
    limit = get_settings().evidence_max_file_bytes
    return [(f.filename or "file", f.file.read(limit + 1)) for f in files]


def _dispute_json(session: Session, dispute) -> dict:
    return DisputeOut.model_validate(service.dispute_json(session, dispute)).model_dump(
        mode="json")


@router.post("/escrows/{escrow_id}/dispute", status_code=201, response_model=DisputeOut)
def open_dispute(
    escrow_id: uuid.UUID,
    reason: str = Form(..., max_length=2000),
    explanation: str | None = Form(default=None, max_length=4000),
    files: list[UploadFile] = File(default=[]),
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> JSONResponse:
    service.load_visible_escrow(session, escrow_id, principal, "dispute.open")
    cleaned_reason, cleaned_explanation, validated = service.validate_opening(
        reason, explanation, _read_uploads(files))

    def operation():
        dispute = service.open_dispute(session, escrow_id, principal, cleaned_reason,
                                       cleaned_explanation, validated)
        return 201, _dispute_json(session, dispute), dispute.id

    ctx = IdempotencyContext.build(
        "USER", principal.user_id, "dispute.open", key,
        {"escrow_id": str(escrow_id), "reason": cleaned_reason,
         "explanation": cleaned_explanation, "files": [f.sha256 for f in validated]})
    return run_idempotent(session, ctx, operation).to_response()


@router.get("/disputes/{dispute_id}", response_model=DisputeOut)
def get_dispute(
    dispute_id: uuid.UUID,
    principal: HumanPrincipal = Depends(current_human),
    session: Session = Depends(get_session),
) -> DisputeOut:
    return DisputeOut.model_validate(service.get_dispute(session, dispute_id, principal))


@router.post("/disputes/{dispute_id}/evidence", status_code=201,
             response_model=DisputeEvidenceOut)
def submit_evidence(
    dispute_id: uuid.UUID,
    explanation: str = Form(..., max_length=4000),
    files: list[UploadFile] = File(default=[]),
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(require_participant_user),
    session: Session = Depends(get_session),
) -> JSONResponse:
    service.load_visible(session, dispute_id, principal, "dispute.evidence")
    cleaned, validated = service.validate_evidence(explanation, _read_uploads(files))

    def operation():
        evidence = service.add_evidence(session, dispute_id, principal, cleaned, validated)
        body = DisputeEvidenceOut.model_validate(
            service.evidence_json(session, evidence)).model_dump(mode="json")
        return 201, body, evidence.id

    ctx = IdempotencyContext.build(
        "USER", principal.user_id, "dispute.evidence", key,
        {"dispute_id": str(dispute_id), "explanation": cleaned,
         "files": [f.sha256 for f in validated]})
    return run_idempotent(session, ctx, operation).to_response()
