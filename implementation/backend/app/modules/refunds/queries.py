"""Read-only refund-proposal queries for escrow read models (no escrow import)."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.refunds.models import RefundProposal


def pending_for_escrow(session: Session, escrow_id: uuid.UUID) -> RefundProposal | None:
    return session.execute(select(RefundProposal).where(
        RefundProposal.escrow_id == escrow_id, RefundProposal.status == "PENDING")
    ).scalar_one_or_none()


def latest_for_escrow(session: Session, escrow_id: uuid.UUID) -> RefundProposal | None:
    return session.execute(
        select(RefundProposal).where(RefundProposal.escrow_id == escrow_id)
        .order_by(RefundProposal.created_at.desc(), RefundProposal.id.desc()).limit(1)
    ).scalar_one_or_none()


def proposal_out(p: RefundProposal) -> dict[str, Any]:
    return {"id": p.id, "proposer_role": p.proposer_role, "reason": p.reason,
            "status": p.status, "created_at": p.created_at}


def latest_out(session: Session, escrow_id: uuid.UUID) -> dict[str, Any] | None:
    p = latest_for_escrow(session, escrow_id)
    return proposal_out(p) if p else None
