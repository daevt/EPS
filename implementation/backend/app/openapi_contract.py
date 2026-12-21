"""Contract alignment for the generated OpenAPI document (T132).

Gives each route the ``operationId`` and security requirement from
``specs/001-eps-mvp-escrow/contracts/openapi.yaml`` and declares the three security schemes
(``humanSession``, ``merchantBasic``, ``providerSignature``) so Swagger's "Authorize"
works. The table is code (the spec file is not shipped with the app); the contract test
``tests/api/test_openapi_contract.py`` fails on any drift between the two.
"""

from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.routing import APIRoute

# (method, path) -> (operationId, security scheme names)
OPERATIONS: dict[tuple[str, str], tuple[str, tuple[str, ...]]] = {
    ("POST", "/api/v1/auth/register"): ("register", ()),
    ("POST", "/api/v1/auth/register/verify-mfa"): ("verifyEnrollment", ()),
    ("POST", "/api/v1/auth/login"): ("loginPassword", ()),
    ("POST", "/api/v1/auth/login/mfa"): ("loginMfa", ()),
    ("POST", "/api/v1/auth/logout"): ("logout", ('humanSession',)),
    ("GET", "/api/v1/auth/me"): ("me", ('humanSession',)),
    ("GET", "/api/v1/escrows"): ("listEscrows", ('humanSession',)),
    ("POST", "/api/v1/escrows"): ("createEscrow", ('humanSession',)),
    ("GET", "/api/v1/escrows/{escrow_id}"): ("getEscrow", ('humanSession',)),
    ("POST", "/api/v1/escrows/{escrow_id}/seller-response"): ("respondToTerms", ('humanSession',)),
    ("POST", "/api/v1/escrows/{escrow_id}/cancel"): ("cancelEscrow", ('humanSession',)),
    ("POST", "/api/v1/escrows/{escrow_id}/funding"): ("fundEscrow", ('humanSession',)),
    ("POST", "/api/v1/escrows/{escrow_id}/delivery"): ("recordDelivery", ('humanSession',)),
    ("POST", "/api/v1/escrows/{escrow_id}/release"):
        ("confirmAcceptanceAndRelease", ('humanSession',)),
    ("POST", "/api/v1/escrows/{escrow_id}/refund-proposals"): ("proposeRefund", ('humanSession',)),
    ("POST", "/api/v1/escrows/{escrow_id}/refund-proposals/{proposal_id}/withdraw"):
        ("withdrawRefund", ('humanSession',)),
    ("POST", "/api/v1/escrows/{escrow_id}/refund-proposals/{proposal_id}/response"):
        ("respondToRefund", ('humanSession',)),
    ("POST", "/api/v1/escrows/{escrow_id}/dispute"): ("openDispute", ('humanSession',)),
    ("GET", "/api/v1/disputes/{dispute_id}"): ("getDispute", ('humanSession',)),
    ("POST", "/api/v1/disputes/{dispute_id}/evidence"):
        ("submitDisputeEvidence", ('humanSession',)),
    ("GET", "/api/v1/files/{file_id}"): ("downloadEvidenceFile", ('humanSession',)),
    ("GET", "/api/v1/notifications"): ("listNotifications", ('humanSession',)),
    ("POST", "/api/v1/notifications/{notification_id}/read"):
        ("markNotificationRead", ('humanSession',)),
    ("GET", "/api/v1/admin/disputes"): ("adminListDisputes", ('humanSession',)),
    ("GET", "/api/v1/admin/disputes/{dispute_id}"): ("adminGetDispute", ('humanSession',)),
    ("POST", "/api/v1/admin/disputes/{dispute_id}/decision"):
        ("adminResolveDispute", ('humanSession',)),
    ("GET", "/api/v1/admin/policy"): ("adminGetPolicy", ('humanSession',)),
    ("GET", "/api/v1/admin/policy/versions"): ("adminListPolicyVersions", ('humanSession',)),
    ("POST", "/api/v1/admin/policy/versions"): ("adminPublishPolicy", ('humanSession',)),
    ("GET", "/api/v1/admin/analytics"): ("adminAnalytics", ('humanSession',)),
    ("GET", "/api/v1/admin/audit-events"): ("adminAuditEvents", ('humanSession',)),
    ("GET", "/api/v1/admin/payment-attempts"): ("adminListAttempts", ('humanSession',)),
    ("POST", "/api/v1/admin/payment-attempts/{attempt_id}/status-query"):
        ("adminQueryAttempt", ('humanSession',)),
    ("POST", "/api/v1/admin/payment-attempts/{attempt_id}/retry"):
        ("adminRetryPayout", ('humanSession',)),
    ("GET", "/api/v1/admin/reconciliation-flags"): ("adminListFlags", ('humanSession',)),
    ("POST", "/api/v1/merchant/escrows"): ("merchantCreateEscrow", ('merchantBasic',)),
    ("GET", "/api/v1/merchant/escrows"): ("merchantListEscrows", ('merchantBasic',)),
    ("GET", "/api/v1/merchant/escrows/{reference}"): ("merchantGetEscrow", ('merchantBasic',)),
    ("POST", "/api/v1/provider-callbacks/{provider}"): ("providerCallback", ('providerSignature',)),
}

SECURITY_SCHEMES: dict[str, dict[str, Any]] = {
    "humanSession": {
        "type": "apiKey", "in": "cookie", "name": "eps_session",
        "description": "Server-side session. Mutating requests also require header "
                       "X-CSRF-Token matching cookie eps_csrf.",
    },
    "merchantBasic": {
        "type": "http", "scheme": "basic",
        "description": "Merchant client_id / client_secret. Not accepted by human login.",
    },
    "providerSignature": {"type": "apiKey", "in": "header", "name": "X-Provider-Signature"},
}


def apply(app: FastAPI) -> None:
    """Call after all routers are included."""
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in route.methods:
            entry = OPERATIONS.get((method, route.path))
            if entry is None:
                continue
            route.operation_id = entry[0]

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            schema = get_openapi(title=app.title, version=app.version,
                                 description=app.description, routes=app.routes)
            schema.setdefault("components", {})["securitySchemes"] = SECURITY_SCHEMES
            for path, methods in schema["paths"].items():
                for method, operation in methods.items():
                    entry = OPERATIONS.get((method.upper(), path))
                    if entry is not None:  # exactly the contract's requirement, once
                        operation["security"] = [{s: []} for s in entry[1]]
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]
