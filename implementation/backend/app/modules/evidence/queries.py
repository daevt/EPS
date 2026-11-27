"""Read-only evidence queries (no escrow import, so escrow read models may use them)."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.evidence.models import EvidenceFile


def file_out(f: EvidenceFile) -> dict[str, Any]:
    return {"id": f.id, "filename": f.original_filename, "media_type": f.media_type,
            "size_bytes": f.size_bytes, "download_url": f"/api/v1/files/{f.id}"}


def files_for_delivery(session: Session, delivery_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = session.execute(select(EvidenceFile).where(EvidenceFile.delivery_id == delivery_id)
                           .order_by(EvidenceFile.created_at, EvidenceFile.id)).scalars()
    return [file_out(f) for f in rows]


def files_for_dispute_evidence(session: Session,
                               evidence_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = session.execute(select(EvidenceFile)
                           .where(EvidenceFile.dispute_evidence_id == evidence_id)
                           .order_by(EvidenceFile.created_at, EvidenceFile.id)).scalars()
    return [file_out(f) for f in rows]


def count_for_delivery(session: Session, delivery_id: uuid.UUID) -> int:
    return len(files_for_delivery(session, delivery_id))
