"""Read-only dispute queries for escrow read models and eligibility (no escrow import)."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.disputes.models import Dispute, DisputeDecision, DisputeEvidence
from app.modules.evidence import queries as evidence_queries


def for_escrow(session: Session, escrow_id: uuid.UUID) -> Dispute | None:
    return session.execute(select(Dispute).where(Dispute.escrow_id == escrow_id)
                           ).scalar_one_or_none()


def summary_out(session: Session, escrow_id: uuid.UUID) -> dict[str, Any] | None:
    d = for_escrow(session, escrow_id)
    return {"id": d.id, "status": d.status} if d else None


def decision_for(session: Session, dispute_id: uuid.UUID) -> DisputeDecision | None:
    return session.execute(select(DisputeDecision)
                           .where(DisputeDecision.dispute_id == dispute_id)
                           ).scalar_one_or_none()


def evidence_for(session: Session, dispute_id: uuid.UUID) -> list[DisputeEvidence]:
    return list(session.execute(select(DisputeEvidence)
                                .where(DisputeEvidence.dispute_id == dispute_id)
                                .order_by(DisputeEvidence.revision)).scalars())


def evidence_out(session: Session, e: DisputeEvidence) -> dict[str, Any]:
    return {"id": e.id, "revision": e.revision, "author_role": e.author_role,
            "explanation": e.explanation, "created_at": e.created_at,
            "files": evidence_queries.files_for_dispute_evidence(session, e.id)}


def dispute_out(session: Session, d: Dispute) -> dict[str, Any]:
    decision = decision_for(session, d.id)
    return {
        "id": d.id,
        "escrow_id": d.escrow_id,
        "opener_role": d.opener_role,
        "reason": d.reason,
        "status": d.status,
        "evidence_revision": d.evidence_revision,
        "opened_at": d.opened_at,
        "resolved_at": d.resolved_at,
        "evidence": [evidence_out(session, e) for e in evidence_for(session, d.id)],
        "decision": {"outcome": decision.outcome, "reason": decision.reason,
                     "reviewed_revision": decision.reviewed_revision,
                     "decided_at": decision.decided_at} if decision else None,
    }
