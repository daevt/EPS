"""Admin dependencies (T112; spec FR-075, FR-081, analysis C2).

``admin_viewed`` = permission check + one committed ``ADMIN_VIEWED`` audit row per admin read:
it records the permission used, the operation, path ids and filters, and the correlation id
(added by the audit service) — never the result data.
"""

from collections.abc import Callable

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.principals import HumanPrincipal
from app.db import get_session, transaction
from app.modules.admin import service
from app.modules.auth.deps import require_permission


def admin_viewed(permission: str, operation: str) -> Callable[..., HumanPrincipal]:
    guard = require_permission(permission)

    def dependency(
        request: Request,
        principal: HumanPrincipal = Depends(guard),
        session: Session = Depends(get_session),
    ) -> HumanPrincipal:
        with transaction(session):
            service.record_admin_view(
                session, principal, permission=permission, operation=operation,
                path_params={k: str(v) for k, v in request.path_params.items()},
                filters=dict(request.query_params))
        return principal

    return dependency
