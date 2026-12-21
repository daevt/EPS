"""Admin use cases that span modules (T111–T112). Thin delegation keeps the admin router
inside the architecture rules (routers import only their own service)."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import Forbidden
from app.core.principals import HumanPrincipal
from app.modules.audit import service as audit
from app.modules.disputes import service as disputes
from app.modules.policy import service as policy


def record_admin_view(session: Session, principal: HumanPrincipal, *, permission: str,
                      operation: str, path_params: dict[str, str],
                      filters: dict[str, str]) -> None:
    audit.record(session, actor_type="ADMIN", actor_id=principal.user_id,
                 event_type="ADMIN_VIEWED",
                 details={"permission": permission, "operation": operation,
                          "path": path_params, "filters": filters})


def list_disputes(session: Session, status: str | None) -> list[dict[str, Any]]:
    return disputes.list_disputes(session, status)


def dispute_review(session: Session, dispute_id: uuid.UUID,
                   principal: HumanPrincipal) -> dict[str, Any]:
    return disputes.admin_review(session, dispute_id, principal.user_id)


def decide_dispute(session: Session, principal: HumanPrincipal, dispute_id: uuid.UUID,
                   outcome: str, reason: str, reviewed_revision: int):
    return disputes.decide(session, principal, dispute_id, outcome, reason, reviewed_revision)


def escrow_detail(session: Session, escrow, user_id: uuid.UUID) -> dict[str, Any]:
    return disputes.escrow_detail(session, escrow, user_id)


def dispatch_attempt(session: Session, attempt_id: uuid.UUID) -> None:
    disputes.dispatch_attempt(session, attempt_id)


# ----------------------------------------------------------------------------- A2 policy

def _require(principal: HumanPrincipal, permission: str) -> None:
    if not principal.is_admin or permission not in principal.permissions:
        raise Forbidden(f"Requires permission {permission}", code="PERMISSION_REQUIRED")


def current_policy(session: Session) -> dict[str, Any]:
    return policy.version_out(policy.current(session))


def policy_history(session: Session) -> list[dict[str, Any]]:
    return [policy.version_out(v) for v in policy.history(session)]


def publish_policy(session: Session, principal: HumanPrincipal, *, base_version: int,
                   goods: bool, services: bool, reason: str) -> tuple[dict[str, Any], bool]:
    _require(principal, "POLICY_MANAGE")
    version, created = policy.publish(session, admin_id=principal.user_id,
                                      base_version=base_version, goods=goods,
                                      services=services, reason=reason)
    return policy.version_out(version), created
