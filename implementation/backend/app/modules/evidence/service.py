"""Evidence storage and authorized download (T091; spec FR-086–FR-088)."""

import uuid
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core import clock
from app.core.authorization import assert_escrow_visible
from app.core.errors import NotFound
from app.core.principals import HumanPrincipal
from app.modules.escrow import service as escrow_service
from app.modules.evidence import storage
from app.modules.evidence.models import EvidenceFile
from app.modules.evidence.validation import ValidatedFile


def store_files(
    session: Session,
    *,
    escrow_id: uuid.UUID,
    uploader_id: uuid.UUID,
    files: list[ValidatedFile],
    delivery_id: uuid.UUID | None = None,
    dispute_evidence_id: uuid.UUID | None = None,
) -> list[EvidenceFile]:
    """Write already-validated files and their metadata (caller's transaction).

    ``created_at`` is spaced by 1 microsecond so files keep their submission order even
    when the system clock is coarse (Windows ~15 ms); listings order by (created_at, id).
    """
    rows = []
    base = clock.now()
    for i, f in enumerate(files):
        key = storage.write(f.sha256, f.content)
        row = EvidenceFile(escrow_id=escrow_id, delivery_id=delivery_id,
                           dispute_evidence_id=dispute_evidence_id,
                           original_filename=f.original_filename, media_type=f.media_type,
                           size_bytes=f.size_bytes, sha256=f.sha256, storage_key=key,
                           uploaded_by=uploader_id,
                           created_at=base + timedelta(microseconds=i))
        session.add(row)
        rows.append(row)
    session.flush()
    return rows


def audit_summary(files: list[ValidatedFile]) -> list[dict]:
    """File facts for audit details — never the content (FR-088)."""
    return [{"name": f.original_filename, "size": f.size_bytes, "sha256": f.sha256}
            for f in files]


def download(session: Session, file_id: uuid.UUID,
             principal: HumanPrincipal) -> tuple[EvidenceFile, bytes]:
    """Buyer/Seller of the escrow, or an Admin holding DISPUTE_RESOLVE; others get 404."""
    f = session.get(EvidenceFile, file_id)
    if f is None:
        raise NotFound("File not found")
    is_dispute_admin = principal.is_admin and "DISPUTE_RESOLVE" in principal.permissions
    if not is_dispute_admin:
        escrow = escrow_service.get(session, f.escrow_id)
        assert_escrow_visible(session, escrow, principal, "evidence.download")
    return f, storage.read(f.storage_key)
