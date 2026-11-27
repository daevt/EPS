"""S2 Record Delivery/Service Completion (T093; spec FR-014, S2-AC1…AC8).

Recording delivery moves the escrow to DELIVERED only — it NEVER moves money. The escrow's
CAPTURED policy decides whether at least one attachment is required (AS-15, S2-AC3).
"""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.authorization import party_role
from app.core.errors import Forbidden, ValidationFailed
from app.core.principals import HumanPrincipal
from app.modules.delivery.models import Delivery
from app.modules.escrow import actions
from app.modules.escrow import service as escrow_service
from app.modules.evidence import service as evidence_service
from app.modules.evidence.validation import UploadedFile, ValidatedFile, validate_submission
from app.modules.notifications import service as notifications


def validate_upload(explanation: str, uploads: list[tuple[str, bytes]]
                    ) -> tuple[str, list[ValidatedFile]]:
    """Validate the whole submission before anything is stored (FR-087)."""
    return validate_submission(explanation, [UploadedFile(n, c) for n, c in uploads])


def load_visible(session: Session, escrow_id: uuid.UUID, principal: HumanPrincipal):
    return escrow_service.load_visible(session, escrow_id, principal, "escrow.delivery")


def escrow_detail(session: Session, escrow, user_id: uuid.UUID) -> dict[str, Any]:
    return escrow_service.detail(session, escrow, user_id)


def record_delivery(session: Session, escrow_id: uuid.UUID, principal: HumanPrincipal,
                    description: str, files: list[ValidatedFile]):
    escrow = escrow_service.lock_escrow(session, escrow_id)
    role = party_role(escrow, principal.user_id)
    if role != actions.SELLER:
        raise Forbidden("Only the Seller can record delivery", code="NOT_SELLER")
    if escrow.state != "HELD":
        raise escrow_service.state_conflict(escrow, "Recording delivery")
    blocked = actions.blocking_conflict(escrow, escrow_service.action_context(session, escrow))
    if blocked:
        raise blocked
    if escrow_service.evidence_required(session, escrow) and not files:
        raise ValidationFailed(
            "This escrow's policy requires at least one evidence attachment",
            code="EVIDENCE_REQUIRED",
            errors=[{"field": "files", "message": "at least one file required"}])

    delivery = Delivery(escrow_id=escrow.id, seller_id=principal.user_id,
                        description=description)
    session.add(delivery)
    session.flush()
    evidence_service.store_files(session, escrow_id=escrow.id, uploader_id=principal.user_id,
                                 files=files, delivery_id=delivery.id)
    escrow_service.transition(session, escrow, "S2", actor_type="USER",
                              actor_id=principal.user_id,
                              details={"files": evidence_service.audit_summary(files)})
    notifications.create(session, recipient_id=escrow.buyer_id, escrow_id=escrow.id,
                         type="DELIVERY_RECORDED",
                         message=f"The Seller recorded delivery for {escrow.reference}. "
                                 "Review it and confirm acceptance to release funds.")
    return escrow
