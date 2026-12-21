"""Human authentication and authorization dependencies (T032; spec ACT-5, ACT-6, FR-075).

Denials that must be audited are committed before the error is raised, so the audit row
survives the request's failure.
"""

from collections.abc import Callable

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, Unauthorized
from app.core.principals import HumanPrincipal
from app.db import get_session, transaction
from app.modules.audit import service as audit
from app.modules.auth import service as auth_service
from app.modules.users import service as users

SESSION_COOKIE = "eps_session"
CSRF_COOKIE = "eps_csrf"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def current_human(request: Request, session: Session = Depends(get_session)) -> HumanPrincipal:
    resolved = auth_service.resolve_session(session, request.cookies.get(SESSION_COOKIE))
    if resolved is None:
        raise Unauthorized("Authentication required", code="UNAUTHENTICATED")
    if request.method not in SAFE_METHODS and not auth_service.csrf_matches(
        resolved.session, request.headers.get(CSRF_HEADER)
    ):
        raise Forbidden("Missing or invalid CSRF token", code="CSRF_INVALID")
    user = resolved.user
    return HumanPrincipal(
        user_id=user.id,
        role=user.role,
        login_identifier=user.login_identifier,
        display_name=user.display_name,
        session_id=resolved.session.id,
        permissions=users.permissions(session, user),
    )


def _deny(session: Session, principal: HumanPrincipal, request: Request, reason: str,
          code: str) -> Forbidden:
    with transaction(session):
        audit.record(
            session,
            actor_type=principal.audit_actor_type,
            actor_id=principal.user_id,
            event_type="ACCESS_DENIED",
            reason=reason,
            details={"method": request.method, "path": request.url.path},
        )
    return Forbidden(reason, code=code)


def require_role(role: str) -> Callable[..., HumanPrincipal]:
    def dependency(
        request: Request,
        principal: HumanPrincipal = Depends(current_human),
        session: Session = Depends(get_session),
    ) -> HumanPrincipal:
        if principal.role != role:
            raise _deny(session, principal, request, f"Requires role {role}", "ROLE_REQUIRED")
        return principal

    return dependency


def require_permission(permission: str) -> Callable[..., HumanPrincipal]:
    """Admin role AND the specific permission (ACT-5)."""

    def dependency(
        request: Request,
        principal: HumanPrincipal = Depends(current_human),
        session: Session = Depends(get_session),
    ) -> HumanPrincipal:
        if not principal.is_admin or permission not in principal.permissions:
            raise _deny(session, principal, request, f"Requires permission {permission}",
                        "PERMISSION_REQUIRED")
        return principal

    return dependency


def require_participant_user(
    request: Request,
    principal: HumanPrincipal = Depends(current_human),
    session: Session = Depends(get_session),
) -> HumanPrincipal:
    """Escrow-participant endpoints: Admin accounts are never parties (ACT-6)."""
    if principal.is_admin:
        raise _deny(session, principal, request, "Admin accounts cannot act as escrow parties",
                    "ADMIN_NOT_PARTICIPANT")
    return principal
