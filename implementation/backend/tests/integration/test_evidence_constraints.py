"""T088/T092/T095 — evidence, delivery and refund-proposal table constraints and triggers."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.modules.delivery.models import Delivery
from app.modules.evidence.models import EvidenceFile
from app.modules.refunds.models import RefundProposal
from tests.factories import PDF_BYTES, force_state, make_escrow, record_delivery_via_service


@pytest.fixture
def delivered(db_session):
    from tests.factories import make_user

    seller = make_user(db_session)
    escrow = make_escrow(db_session, seller=seller)
    force_state(db_session, escrow, "HELD")
    record_delivery_via_service(db_session, escrow, seller, [("p.pdf", PDF_BYTES)])
    return escrow, seller


def _file(escrow, seller, **kw):
    values = dict(escrow_id=escrow.id, original_filename="f", media_type="application/pdf",
                  size_bytes=1, sha256="0" * 64, storage_key="k", uploaded_by=seller.id)
    values.update(kw)
    return EvidenceFile(**values)


def _violates(db_session, obj) -> str:
    with pytest.raises(IntegrityError) as exc, db_session.begin_nested():
        db_session.add(obj)
        db_session.flush()
    return exc.value.orig.diag.constraint_name


def test_evidence_file_constraints(db_session, delivered):
    escrow, seller = delivered
    d = db_session.query(Delivery).filter_by(escrow_id=escrow.id).one()
    assert _violates(db_session, _file(escrow, seller)) == "ck_evidence_files_one_owner"
    assert _violates(db_session, _file(escrow, seller, delivery_id=d.id,
                                       dispute_evidence_id=uuid.uuid4())) == \
        "ck_evidence_files_one_owner"
    assert _violates(db_session, _file(escrow, seller, delivery_id=d.id,
                                       size_bytes=10485761)) == "ck_evidence_files_size"
    assert _violates(db_session, _file(escrow, seller, delivery_id=d.id,
                                       media_type="application/x-msdownload")) == \
        "ck_evidence_files_media_type"
    assert _violates(db_session, _file(escrow, seller, delivery_id=uuid.uuid4())) == \
        "fk_evidence_files_delivery_id_deliveries"


def test_one_delivery_per_escrow(db_session, delivered):
    escrow, seller = delivered
    assert _violates(db_session, Delivery(escrow_id=escrow.id, seller_id=seller.id,
                                          description="again")) == "uq_deliveries_escrow_id"


@pytest.mark.parametrize("statement", [
    "UPDATE deliveries SET description = 'changed'", "DELETE FROM deliveries",
    "UPDATE evidence_files SET original_filename = 'x'", "DELETE FROM evidence_files",
])
def test_delivery_and_evidence_are_immutable(db_session, delivered, statement):
    with pytest.raises(DBAPIError, match="immutable"), db_session.begin_nested():
        db_session.execute(text(statement))


def test_refund_proposal_constraints_and_final_immutability(db_session, delivered):
    escrow, seller = delivered

    def proposal(**kw):
        v = dict(escrow_id=escrow.id, proposer_id=seller.id, proposer_role="SELLER",
                 reason="r", status="PENDING")
        v.update(kw)
        return RefundProposal(**v)

    db_session.add(proposal())
    db_session.flush()
    assert _violates(db_session, proposal()) == "uq_refund_proposals_pending_per_escrow"
    assert _violates(db_session, proposal(status="WITHDRAWN", responder_id=seller.id)) == \
        "ck_refund_proposals_no_self_response"
    assert _violates(db_session, proposal(status="LOST")) == "ck_refund_proposals_status"
    db_session.execute(text("UPDATE refund_proposals SET status = 'REJECTED'"))
    with pytest.raises(DBAPIError, match="immutable"), db_session.begin_nested():
        db_session.execute(text("UPDATE refund_proposals SET status = 'APPROVED'"))
