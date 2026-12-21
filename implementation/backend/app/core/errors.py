"""Domain errors and RFC 9457 problem+json rendering (plan.md §4.2).

Every error response carries a stable machine ``code`` and the request ``correlation_id``.
"""

from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_context import get_correlation_id

PROBLEM_CONTENT_TYPE = "application/problem+json"


class DomainError(Exception):
    status: int = 400
    code: str = "BAD_REQUEST"

    def __init__(
        self,
        detail: str | None = None,
        *,
        code: str | None = None,
        errors: list[dict[str, str]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail or self.code)
        self.detail = detail
        if code:
            self.code = code
        self.errors = errors
        self.headers = headers


class BadRequest(DomainError):
    status, code = 400, "BAD_REQUEST"


class Unauthorized(DomainError):
    status, code = 401, "UNAUTHENTICATED"


class Forbidden(DomainError):
    status, code = 403, "FORBIDDEN"


class NotFound(DomainError):
    status, code = 404, "NOT_FOUND"


class MethodNotAllowed(DomainError):
    status, code = 405, "METHOD_NOT_ALLOWED"


class Conflict(DomainError):
    status, code = 409, "CONFLICT"

    def __init__(self, code: str = "CONFLICT", detail: str | None = None) -> None:
        super().__init__(detail, code=code)


class PayloadTooLarge(DomainError):
    status, code = 413, "PAYLOAD_TOO_LARGE"


class ValidationFailed(DomainError):
    status, code = 422, "VALIDATION_FAILED"


class Locked(DomainError):
    status, code = 423, "LOCKED"


class Unavailable(DomainError):
    status, code = 503, "TEMPORARILY_UNAVAILABLE"


# Constraint name -> stable problem code. Modules register their constraints at import
# time; unknown integrity errors map to a generic 409 CONFLICT.
CONSTRAINT_CODES: dict[str, str] = {}


def register_constraint_codes(mapping: dict[str, str]) -> None:
    CONSTRAINT_CODES.update(mapping)


def problem(
    status: int,
    code: str,
    detail: str | None = None,
    errors: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"https://eps.local/problems/{code.lower().replace('_', '-')}",
        "title": HTTPStatus(status).phrase,
        "status": status,
        "code": code,
        "correlation_id": get_correlation_id(),
    }
    if detail:
        body["detail"] = detail
    if errors:
        body["errors"] = errors
    return JSONResponse(
        body, status_code=status, media_type=PROBLEM_CONTENT_TYPE, headers=headers
    )


def _constraint_name(exc: IntegrityError) -> str | None:
    diag = getattr(getattr(exc, "orig", None), "diag", None)
    return getattr(diag, "constraint_name", None)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(_: Request, exc: DomainError) -> JSONResponse:
        return problem(exc.status, exc.code, exc.detail, exc.errors, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"field": ".".join(str(p) for p in e.get("loc", ())[1:]), "message": e.get("msg", "")}
            for e in exc.errors()
        ]
        return problem(422, "VALIDATION_FAILED", "Request validation failed", errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {
            401: "UNAUTHENTICATED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
        }.get(exc.status_code, "HTTP_ERROR")
        return problem(exc.status_code, code, str(exc.detail) if exc.detail else None,
                       headers=getattr(exc, "headers", None))

    @app.exception_handler(IntegrityError)
    async def _integrity(_: Request, exc: IntegrityError) -> JSONResponse:
        name = _constraint_name(exc)
        code = CONSTRAINT_CODES.get(name or "", "CONFLICT")
        return problem(409, code, "The request conflicts with the current state")

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, __: Exception) -> JSONResponse:
        # Never leak stack traces or internals to clients.
        return problem(500, "INTERNAL_ERROR", "An unexpected error occurred")
