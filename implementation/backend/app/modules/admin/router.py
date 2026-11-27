"""Admin endpoints: A1 disputes (T112), A2 policy (T117), A3 analytics (T118), A4 audit
trail (T119), A5 reconciliation (T122). Every route checks its own permission (FR-075);
every admin read records one ``ADMIN_VIEWED`` audit row.

There is deliberately no route to mark a payment successful, set a money-final state,
change a payout direction, dismiss a reconciliation flag, or edit/delete audit events.
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.errors import MethodNotAllowed, ValidationFailed
from app.core.idempotency import IdempotencyContext, require_idempotency_key, run_idempotent
from app.core.principals import HumanPrincipal
from app.db import get_session
from app.modules.admin import analytics_service, audit_trail_service, service
from app.modules.admin import reconciliation_service as reconciliation
from app.modules.admin.deps import admin_viewed
from app.modules.admin.schemas import (
    AdminDisputeReview,
    AnalyticsOut,
    AuditEventPage,
    PaymentAttemptOut,
    PolicyUpdateRequest,
    PolicyVersionOut,
    ReconciliationFlagOut,
    ReconciliationResultOut,
    RetryRequest,
)
from app.modules.auth.deps import require_permission
from app.modules.disputes.schemas import DisputeDecisionRequest, DisputeOut
from app.modules.escrow.schemas import EscrowDetail

router = APIRouter(prefix="/admin", tags=["admin"])
DISPUTE_RESOLVE = "DISPUTE_RESOLVE"
_list_viewer = admin_viewed(DISPUTE_RESOLVE, "admin.disputes.list")
_review_viewer = admin_viewed(DISPUTE_RESOLVE, "admin.disputes.review")
_dispute_resolver = require_permission(DISPUTE_RESOLVE)
_policy_viewer = admin_viewed("POLICY_MANAGE", "admin.policy.current")
_policy_history_viewer = admin_viewed("POLICY_MANAGE", "admin.policy.versions")
_policy_manager = require_permission("POLICY_MANAGE")
_analytics_viewer = admin_viewed("ANALYTICS_VIEW", "admin.analytics")
_audit_viewer = admin_viewed("AUDIT_VIEW", "admin.audit_events")
_attempts_viewer = admin_viewed("RECONCILE", "admin.payment_attempts")
_flags_viewer = admin_viewed("RECONCILE", "admin.reconciliation_flags")
_reconciler = require_permission("RECONCILE")
ATTEMPT_STATUSES = {"PENDING", "UNKNOWN", "SUCCEEDED", "FAILED"}


@router.get("/disputes", response_model=list[DisputeOut])
def list_disputes(
    status: Literal["OPEN", "RESOLVED"] | None = Query(default=None),
    principal: HumanPrincipal = Depends(_list_viewer),
    session: Session = Depends(get_session),
) -> list[DisputeOut]:
    return [DisputeOut.model_validate(d) for d in service.list_disputes(session, status)]


@router.get("/disputes/{dispute_id}", response_model=AdminDisputeReview)
def review_dispute(
    dispute_id: uuid.UUID,
    principal: HumanPrincipal = Depends(_review_viewer),
    session: Session = Depends(get_session),
) -> AdminDisputeReview:
    return AdminDisputeReview.model_validate(
        service.dispute_review(session, dispute_id, principal))


@router.post("/disputes/{dispute_id}/decision", status_code=202, response_model=EscrowDetail)
def decide_dispute(
    dispute_id: uuid.UUID,
    body: DisputeDecisionRequest,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(_dispute_resolver),
    session: Session = Depends(get_session),
) -> JSONResponse:
    """202: dispute RESOLVED, payout reserved, P2/P3 dispatched after commit."""
    created: dict[str, uuid.UUID] = {}

    def operation():
        escrow, attempt_id = service.decide_dispute(session, principal, dispute_id,
                                                    body.outcome, body.reason,
                                                    body.reviewed_revision)
        if attempt_id:
            created["attempt_id"] = attempt_id
        detail = EscrowDetail.model_validate(
            service.escrow_detail(session, escrow, principal.user_id)).model_dump(mode="json")
        return 202, detail, escrow.id

    ctx = IdempotencyContext.build("USER", principal.user_id, "admin.dispute_decision", key,
                                   {"dispute_id": str(dispute_id), **body.model_dump()})
    result = run_idempotent(session, ctx, operation)
    if not result.replayed and "attempt_id" in created:
        service.dispatch_attempt(session, created["attempt_id"])
    return result.to_response()


# ----------------------------------------------------------------------------- A2 policy

@router.get("/policy", response_model=PolicyVersionOut)
def get_policy(principal: HumanPrincipal = Depends(_policy_viewer),
               session: Session = Depends(get_session)) -> PolicyVersionOut:
    return PolicyVersionOut.model_validate(service.current_policy(session))


@router.get("/policy/versions", response_model=list[PolicyVersionOut])
def list_policy_versions(principal: HumanPrincipal = Depends(_policy_history_viewer),
                         session: Session = Depends(get_session)) -> list[PolicyVersionOut]:
    return [PolicyVersionOut.model_validate(v) for v in service.policy_history(session)]


@router.post("/policy/versions", status_code=201, response_model=PolicyVersionOut)
def publish_policy(
    body: PolicyUpdateRequest,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(_policy_manager),
    session: Session = Depends(get_session),
) -> JSONResponse:
    """201 new version; 200 identical settings (current version returned, nothing written)."""

    def operation():
        version, created = service.publish_policy(
            session, principal, base_version=body.base_version,
            goods=body.goods_evidence_required, services=body.services_evidence_required,
            reason=body.change_reason)
        out = PolicyVersionOut.model_validate(version).model_dump(mode="json")
        return (201 if created else 200), out, None

    ctx = IdempotencyContext.build("USER", principal.user_id, "admin.policy_publish", key,
                                   body.model_dump())
    return run_idempotent(session, ctx, operation).to_response()


# ----------------------------------------------------------------------------- A3 analytics

@router.get("/analytics", response_model=AnalyticsOut)
def analytics(
    created_from: datetime = Query(alias="from"),
    created_to: datetime = Query(alias="to"),
    transaction_type: Literal["GOODS", "SERVICES"] | None = Query(default=None),
    principal: HumanPrincipal = Depends(_analytics_viewer),
    session: Session = Depends(get_session),
) -> AnalyticsOut:
    return AnalyticsOut.model_validate(analytics_service.report(
        session, created_from=created_from, created_to=created_to,
        transaction_type=transaction_type))


# ----------------------------------------------------------------------------- A4 audit trail

@router.get("/audit-events", response_model=AuditEventPage)
def audit_events(
    escrow_reference: str | None = Query(default=None, max_length=64),
    occurred_from: datetime | None = Query(default=None, alias="from"),
    occurred_to: datetime | None = Query(default=None, alias="to"),
    event_type: str | None = Query(default=None, max_length=64),
    cursor: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=200),
    principal: HumanPrincipal = Depends(_audit_viewer),
    session: Session = Depends(get_session),
) -> AuditEventPage:
    return AuditEventPage.model_validate(audit_trail_service.events_page(
        session, escrow_reference=escrow_reference, occurred_from=occurred_from,
        occurred_to=occurred_to, event_type=event_type, cursor=cursor, limit=limit))


def _read_only() -> None:
    raise MethodNotAllowed("Audit events are read-only", headers={"Allow": "GET"})


router.add_api_route("/audit-events", _read_only, methods=["POST", "PUT", "PATCH", "DELETE"],
                     include_in_schema=False)
router.add_api_route("/audit-events/{event_id}", _read_only,
                     methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)


# ----------------------------------------------------------------------------- A5 reconcile

def _statuses(raw: str | None) -> list[str] | None:
    if not raw:
        return None
    values = [v.strip().upper() for v in raw.split(",") if v.strip()]
    if not values or any(v not in ATTEMPT_STATUSES for v in values):
        raise ValidationFailed("status must be a comma-separated list of attempt statuses",
                               code="INVALID_FILTER")
    return values


@router.get("/payment-attempts", response_model=list[PaymentAttemptOut])
def list_payment_attempts(
    status: str | None = Query(default=None, max_length=64),
    principal: HumanPrincipal = Depends(_attempts_viewer),
    session: Session = Depends(get_session),
) -> list[PaymentAttemptOut]:
    return [PaymentAttemptOut.model_validate(a)
            for a in reconciliation.worklist(session, _statuses(status))]


@router.post("/payment-attempts/{attempt_id}/status-query",
             response_model=ReconciliationResultOut)
def query_attempt_status(
    attempt_id: uuid.UUID,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(_reconciler),
    session: Session = Depends(get_session),
) -> JSONResponse:
    """Query the original provider (no DB transaction held across the call), then apply the
    answer through the central confirmation service. Never creates a money instruction."""
    attempt = reconciliation.load_attempt(session, attempt_id)
    session.commit()
    answer = reconciliation.ask_provider(attempt)

    def operation():
        body = reconciliation.apply_query_result(session, principal, attempt_id, answer)
        out = ReconciliationResultOut.model_validate(body).model_dump(mode="json")
        return 200, out, attempt_id

    ctx = IdempotencyContext.build("USER", principal.user_id, "admin.attempt_query", key,
                                   {"attempt_id": str(attempt_id)})
    return run_idempotent(session, ctx, operation).to_response()


@router.post("/payment-attempts/{attempt_id}/retry", status_code=202,
             response_model=PaymentAttemptOut)
def retry_payout(
    attempt_id: uuid.UUID,
    body: RetryRequest,
    key: str = Depends(require_idempotency_key),
    principal: HumanPrincipal = Depends(_reconciler),
    session: Session = Depends(get_session),
) -> JSONResponse:
    created: dict[str, uuid.UUID] = {}

    def operation():
        retry = reconciliation.retry_payout(session, principal, attempt_id, body.reason)
        created["attempt_id"] = retry.id
        out = PaymentAttemptOut.model_validate(reconciliation.attempt_json(session, retry))
        return 202, out.model_dump(mode="json"), retry.id

    ctx = IdempotencyContext.build("USER", principal.user_id, "admin.attempt_retry", key,
                                   {"attempt_id": str(attempt_id), **body.model_dump()})
    result = run_idempotent(session, ctx, operation)
    if not result.replayed and "attempt_id" in created:
        reconciliation.dispatch(session, created["attempt_id"])
    return result.to_response()


@router.get("/reconciliation-flags", response_model=list[ReconciliationFlagOut])
def list_flags(
    status: Literal["OPEN", "CLOSED"] | None = Query(default=None),
    principal: HumanPrincipal = Depends(_flags_viewer),
    session: Session = Depends(get_session),
) -> list[ReconciliationFlagOut]:
    return [ReconciliationFlagOut.model_validate(f)
            for f in reconciliation.flags(session, status)]
