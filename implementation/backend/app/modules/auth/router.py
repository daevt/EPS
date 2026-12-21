"""Auth endpoints: U1 Register, U2 Login with MFA, U3 Logout (T034)."""

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import Forbidden
from app.core.principals import HumanPrincipal
from app.db import get_session
from app.modules.auth import service
from app.modules.auth.deps import (
    CSRF_COOKIE,
    CSRF_HEADER,
    SESSION_COOKIE,
    current_human,
)
from app.modules.auth.schemas import (
    AccountActivated,
    EnrollmentStarted,
    EnrollmentVerifyRequest,
    LoginChallenge,
    LoginMfaRequest,
    LoginRequest,
    Me,
    RegisterRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _me(session: Session, user_id) -> Me:
    return Me(**service.profile(session, user_id))


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=EnrollmentStarted)
def register(body: RegisterRequest, session: Session = Depends(get_session)) -> EnrollmentStarted:
    started = service.register_start(
        session, login_identifier=body.login_identifier, display_name=body.display_name,
        password=body.password,
    )
    return EnrollmentStarted(**started.__dict__)


@router.post("/register/verify-mfa", response_model=AccountActivated)
def verify_enrollment(
    body: EnrollmentVerifyRequest, session: Session = Depends(get_session)
) -> AccountActivated:
    user = service.register_verify(session, enrollment_token=body.enrollment_token,
                                   code=body.code)
    return AccountActivated(status="ACTIVE", login_identifier=user.login_identifier)


@router.post("/login", response_model=LoginChallenge)
def login(body: LoginRequest, session: Session = Depends(get_session)) -> LoginChallenge:
    issued = service.login_password(session, login_identifier=body.login_identifier,
                                    password=body.password)
    return LoginChallenge(challenge_token=issued.challenge_token, expires_at=issued.expires_at)


@router.post("/login/mfa", response_model=Me)
def login_mfa(
    body: LoginMfaRequest, response: Response, session: Session = Depends(get_session)
) -> Me:
    result = service.login_mfa(session, challenge_token=body.challenge_token, code=body.code)
    settings = get_settings()
    max_age = settings.SESSION_ABSOLUTE_HOURS * 3600
    response.set_cookie(SESSION_COOKIE, result.session_token, max_age=max_age, httponly=True,
                        secure=settings.COOKIE_SECURE, samesite="lax", path="/")
    response.set_cookie(CSRF_COOKIE, result.csrf_token, max_age=max_age, httponly=False,
                        secure=settings.COOKIE_SECURE, samesite="lax", path="/")
    return _me(session, result.user.id)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, session: Session = Depends(get_session)) -> Response:
    """Idempotent (U3-AC2). A live session additionally requires the CSRF token."""
    token = request.cookies.get(SESSION_COOKIE)
    resolved = service.resolve_session(session, token)
    if resolved is not None and not service.csrf_matches(
        resolved.session, request.headers.get(CSRF_HEADER)
    ):
        raise Forbidden("Missing or invalid CSRF token", code="CSRF_INVALID")
    service.logout(session, token)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return response


@router.get("/me", response_model=Me)
def me(
    principal: HumanPrincipal = Depends(current_human), session: Session = Depends(get_session)
) -> Me:
    return _me(session, principal.user_id)
