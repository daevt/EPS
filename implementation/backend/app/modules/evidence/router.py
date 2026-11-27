"""Authorized evidence downloads (T091)."""

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.principals import HumanPrincipal
from app.db import get_session
from app.modules.auth.deps import current_human
from app.modules.evidence import service

router = APIRouter(prefix="/files", tags=["files"])


@router.get("/{file_id}")
def download_file(
    file_id: uuid.UUID,
    principal: HumanPrincipal = Depends(current_human),
    session: Session = Depends(get_session),
) -> Response:
    f, content = service.download(session, file_id, principal)
    return Response(
        content,
        media_type=f.media_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(f.original_filename)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
