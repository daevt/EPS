"""In-app notifications HTTP surface (T035)."""

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.principals import HumanPrincipal
from app.db import get_session, transaction
from app.modules.auth.deps import current_human
from app.modules.notifications import service
from app.modules.notifications.schemas import NotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
def list_notifications(
    unread_only: bool = False,
    principal: HumanPrincipal = Depends(current_human),
    session: Session = Depends(get_session),
) -> list[NotificationOut]:
    notes = service.list_for(session, principal.user_id, unread_only=unread_only)
    return [NotificationOut.model_validate(n) for n in notes]


@router.post("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(
    notification_id: uuid.UUID,
    principal: HumanPrincipal = Depends(current_human),
    session: Session = Depends(get_session),
) -> Response:
    with transaction(session):
        service.mark_read(session, principal.user_id, notification_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
