"""Simulated Bank and Payment Gateway service (separate process, port 8100).

Never imports ``app.*`` (architecture test). All money here is SIMULATED.
"""

from typing import Any

import httpx
from fastapi import FastAPI

from mock_providers.config import MockSettings
from mock_providers.control_router import router as control_router
from mock_providers.db import build_sessionmaker
from mock_providers.provider_router import router as provider_router


def create_app(settings: MockSettings | None = None, callback_client: Any = None) -> FastAPI:
    settings = settings or MockSettings()  # type: ignore[call-arg]
    application = FastAPI(
        title="Simulated Payment Providers (NOT part of EPS)",
        version="1.0.0",
        description="Simulated Partner Bank and Payment Gateway. No real money.",
    )
    application.state.settings = settings
    application.state.sessionmaker = build_sessionmaker(settings.MOCK_DATABASE_URL)
    application.state.callback_client = callback_client or httpx.Client(timeout=10)

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "mock-providers", "simulated": "true"}

    application.include_router(provider_router)
    application.include_router(control_router)
    return application


def _lazy_app() -> FastAPI:
    return create_app()


class _LazyASGI:
    """Build the app on first use so importing this module needs no database."""

    def __init__(self) -> None:
        self._app: FastAPI | None = None

    async def __call__(self, scope, receive, send):  # pragma: no cover - uvicorn entry
        if self._app is None:
            self._app = _lazy_app()
        await self._app(scope, receive, send)


app = _LazyASGI()
