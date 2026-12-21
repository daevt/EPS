"""EPS FastAPI application factory (plan.md §1, §4)."""

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import openapi_contract
from app.config import get_settings
from app.core.errors import install_error_handlers
from app.core.request_context import RequestIdMiddleware
from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.delivery.router import router as delivery_router
from app.modules.disputes.router import router as disputes_router
from app.modules.escrow.router import router as escrow_router
from app.modules.evidence.router import router as evidence_router
from app.modules.health.router import router as health_router
from app.modules.merchant.router import router as merchant_router
from app.modules.notifications.router import router as notifications_router
from app.modules.payments import sweeper
from app.modules.payments.callbacks_router import router as callbacks_router
from app.modules.refunds.router import router as refunds_router

API_PREFIX = "/api/v1"


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        lifespan=lambda _app: sweeper.lifespan_task(settings.RESULT_SWEEPER_ENABLED),
        title="EPS MVP API (Academic Escrow Simulation)",
        version="1.0.0",
        description="All funds and providers are SIMULATED. See docs/api.md.",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Idempotent-Replayed", "X-Next-Cursor"],
    )
    app.add_middleware(RequestIdMiddleware)
    install_error_handlers(app)

    api = APIRouter(prefix=API_PREFIX)
    api.include_router(health_router)
    api.include_router(auth_router)
    api.include_router(notifications_router)
    api.include_router(escrow_router)
    api.include_router(delivery_router)
    api.include_router(refunds_router)
    api.include_router(disputes_router)
    api.include_router(admin_router)
    api.include_router(merchant_router)
    api.include_router(evidence_router)
    api.include_router(callbacks_router)
    app.include_router(api)
    openapi_contract.apply(app)
    return app


app = create_app()
