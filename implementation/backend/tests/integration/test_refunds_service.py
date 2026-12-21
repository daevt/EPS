"""T098 — refund service guards and ``invalidate_pending`` (used by U5 in Phase 6)."""

import pytest
from sqlalchemy import select

from app.core.errors import Conflict
from app.modules.audit.models import AuditLog
from app.modules.disputes.models import Dispute
from app.modules.refunds import service as refunds
from tests.factories import force_state, make_escrow, make_user, principal_for


@pytest.fixture
def pending(db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    force_state(db_session, escrow, "HELD")
    proposal = refunds.propose(db_session, escrow.id, principal_for(buyer), "damaged")
    return buyer, seller, escrow, proposal


def test_invalidate_pending_marks_proposal_and_audits(db_session, pending):
    buyer, _, escrow, proposal = pending
    dispute = Dispute(escrow_id=escrow.id, opened_by=buyer.id, opener_role="BUYER",
                      reason="r", status="OPEN")
    db_session.add(dispute)
    db_session.flush()
    dispute_id = dispute.id
    result = refunds.invalidate_pending(db_session, escrow, dispute_id, buyer.id)
    assert result.id == proposal.id
    db_session.refresh(proposal)
    assert (proposal.status, proposal.invalidated_by_dispute_id) == ("INVALIDATED", dispute_id)
    assert "REFUND_PROPOSAL_INVALIDATED" in db_session.scalars(
        select(AuditLog.event_type).where(AuditLog.escrow_id == escrow.id)).all()
    assert refunds.invalidate_pending(db_session, escrow, dispute_id, buyer.id) is None


def test_response_rejected_once_payout_reserved(db_session, pending):
    _, seller, escrow, proposal = pending
    force_state(db_session, escrow, "RELEASE_PENDING")
    with pytest.raises(Conflict) as exc:
        refunds.respond(db_session, escrow.id, proposal.id, principal_for(seller), "ACCEPT")
    assert exc.value.code == "PAYOUT_RESERVED"


def test_proposal_from_other_escrow_is_not_found(db_session, pending):
    _, seller, _, proposal = pending
    other = make_escrow(db_session, seller=seller)
    force_state(db_session, other, "HELD")
    from app.core.errors import NotFound

    with pytest.raises(NotFound):
        refunds.respond(db_session, other.id, proposal.id, principal_for(seller), "ACCEPT")
