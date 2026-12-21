"""Policy versions and snapshot capture (T046, T117; spec FR-070, AS-16, S2-AC3).

Only the evidence-required flag per transaction type is configurable. A new version is
published only on change, only against the current version (stale edits rejected) and
applies only to escrows created afterwards (existing snapshots never change).
"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed, register_constraint_codes
from app.modules.audit import service as audit
from app.modules.policy.models import PolicySnapshot, PolicyVersion

# Two Admins publishing from the same base race on version = base + 1.
register_constraint_codes({"uq_policy_versions_version": "STALE_POLICY_VERSION"})
MAX_REASON = 1000


def current(session: Session) -> PolicyVersion:
    """The policy in force: the highest version number."""
    return session.execute(
        select(PolicyVersion).order_by(PolicyVersion.version.desc()).limit(1)
    ).scalar_one()


def capture_snapshot(session: Session, escrow_id: uuid.UUID) -> PolicySnapshot:
    """Copy the current policy onto a new escrow. Snapshots are never updated (trigger)."""
    policy = current(session)
    snapshot = PolicySnapshot(
        escrow_id=escrow_id,
        policy_version_id=policy.id,
        goods_evidence_required=policy.goods_evidence_required,
        services_evidence_required=policy.services_evidence_required,
    )
    session.add(snapshot)
    session.flush()
    return snapshot


def snapshot_for(session: Session, escrow_id: uuid.UUID) -> PolicySnapshot | None:
    return session.execute(
        select(PolicySnapshot).where(PolicySnapshot.escrow_id == escrow_id)
    ).scalar_one_or_none()


def version_number(session: Session, policy_version_id: uuid.UUID) -> int:
    return session.get(PolicyVersion, policy_version_id).version  # type: ignore[union-attr]


def evidence_required(snapshot: PolicySnapshot, transaction_type: str) -> bool:
    """Whether delivery evidence (≥ 1 attachment) is required for this escrow (AS-15)."""
    if transaction_type == "GOODS":
        return snapshot.goods_evidence_required
    if transaction_type == "SERVICES":
        return snapshot.services_evidence_required
    raise ValueError(f"unknown transaction type {transaction_type!r}")


# ----------------------------------------------------------------------------- A2

def version_out(v: PolicyVersion) -> dict[str, Any]:
    return {"version": v.version, "goods_evidence_required": v.goods_evidence_required,
            "services_evidence_required": v.services_evidence_required,
            "change_reason": v.change_reason, "created_at": v.created_at}


def history(session: Session) -> list[PolicyVersion]:
    return list(session.execute(select(PolicyVersion).order_by(PolicyVersion.version.desc())
                                ).scalars())


def publish(session: Session, *, admin_id: uuid.UUID, base_version: int, goods: bool,
            services: bool, reason: str) -> tuple[PolicyVersion, bool]:
    """Returns (version, created). Caller checks POLICY_MANAGE and owns the transaction."""
    cleaned = (reason or "").strip()
    if not cleaned or len(cleaned) > MAX_REASON:
        raise ValidationFailed(f"change_reason must be 1-{MAX_REASON} characters",
                               code="REASON_REQUIRED",
                               errors=[{"field": "change_reason", "message": "required"}])
    now = current(session)
    if base_version != now.version:
        raise Conflict("STALE_POLICY_VERSION",
                       f"Policy version {now.version} was published after version "
                       f"{base_version}; review the current policy first")
    if (goods, services) == (now.goods_evidence_required, now.services_evidence_required):
        return now, False  # A2-AC2: identical settings publish nothing
    new = PolicyVersion(version=now.version + 1, goods_evidence_required=goods,
                        services_evidence_required=services, change_reason=cleaned,
                        created_by=admin_id)
    session.add(new)
    session.flush()
    audit.record(session, actor_type="ADMIN", actor_id=admin_id,
                 event_type="POLICY_VERSION_PUBLISHED", entity_type="policy_version",
                 entity_id=new.id, previous_state=str(now.version), new_state=str(new.version),
                 reason=cleaned,
                 details={"before": {"goods_evidence_required": now.goods_evidence_required,
                                     "services_evidence_required":
                                         now.services_evidence_required},
                          "after": {"goods_evidence_required": goods,
                                    "services_evidence_required": services}})
    return new, True
