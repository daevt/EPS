"""Per-request correlation id (propagated to audit records and problem responses)."""

import uuid
from contextvars import ContextVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)

HEADER = "X-Request-ID"


def get_correlation_id() -> str:
    """Current request id, or a fresh id outside a request (CLI, background tasks)."""
    value = _correlation_id.get()
    return value or str(uuid.uuid4())


def set_correlation_id(value: str | None) -> None:
    _correlation_id.set(value)


class RequestIdMiddleware:
    """Pure ASGI middleware: accepts a sane inbound X-Request-ID or generates one."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        inbound = None
        for name, value in scope.get("headers", []):
            if name.decode("latin-1").lower() == HEADER.lower():
                inbound = value.decode("latin-1")
                break
        rid = inbound if inbound and len(inbound) <= 64 and inbound.isprintable() else None
        rid = rid or str(uuid.uuid4())
        token = _correlation_id.set(rid)

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                message["headers"].append((HEADER.lower().encode(), rid.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_with_header)
        finally:
            _correlation_id.reset(token)
