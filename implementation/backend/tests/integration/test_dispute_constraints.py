"""T107 — dispute tables: one dispute per escrow, unique revisions, one decision,
immutability triggers and the deferred FKs from 0007."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.modules.disputes.models import Dispute, DisputeDecision, DisputeEvidence
from app.modules.evidence.models import EvidenceFile
from app.modules.refunds.models import RefundProposal
from tests.factories import (
    PDF_BYTES,
    add_dispute_evidence_via_service,
    force_state,
    make_admin,
    make_escrow,
    make_user,
    open_dispute_via_service,
)


@pytest.fixture
def disputed(db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    force_state(db_session, escrow, "HELD")
    dispute = open_dispute_via_service(db_session, escrow, buyer, explanation="proof",
                                       files=[("p.pdf", PDF_BYTES)])
    return buyer, seller, escrow, dispute


def _violates(db_session, obj) -> str:
    with pytest.raises(IntegrityError) as exc, db_session.begin_nested():
        db_session.add(obj)
        db_session.flush()
    return exc.value.orig.diag.constraint_name


def _raises_db(db_session, sql: str, **params) -> str:
    with pytest.raises(DBAPIError) as exc, db_session.begin_nested():
        db_session.execute(text(sql), params)
    return str(exc.value.orig)


def test_second_dispute_for_escrow_fails(db_session, disputed):
    buyer, _, escrow, _ = disputed
    assert _violates(db_session, Dispute(escrow_id=escrow.id, opened_by=buyer.id,
                                         opener_role="BUYER", reason="again",
                                         status="OPEN")) == "uq_disputes_escrow_id"


def test_dispute_checks(db_session):
    buyer = make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer)
    base = dict(escrow_id=escrow.id, opened_by=buyer.id, opener_role="BUYER", reason="r",
                status="OPEN")
    assert _violates(db_session, Dispute(**{**base, "reason": "  "})) == "ck_disputes_reason"
    assert _violates(db_session, Dispute(**{**base, "opener_role": "ADMIN"})) == \
        "ck_disputes_opener_role"
    assert _violates(db_session, Dispute(**{**base, "status": "RESOLVED"})) == \
        "ck_disputes_resolved_at"


def test_revision_unique_and_evidence_immutable(db_session, disputed):
    buyer, _, _, dispute = disputed
    assert _violates(db_session, DisputeEvidence(
        dispute_id=dispute.id, author_id=buyer.id, author_role="BUYER", explanation="dup",
        revision=1)) == "uq_dispute_evidence_dispute_revision"
    assert "immutable" in _raises_db(
        db_session, "UPDATE dispute_evidence SET explanation = 'edited' WHERE dispute_id = :d",
        d=dispute.id)
    assert "immutable" in _raises_db(
        db_session, "DELETE FROM dispute_evidence WHERE dispute_id = :d", d=dispute.id)


def test_dispute_guard_trigger(db_session, disputed):
    _, _, _, dispute = disputed
    assert "cannot decrease" in _raises_db(
        db_session, "UPDATE disputes SET evidence_revision = 0 WHERE id = :d", d=dispute.id)
    assert "identity" in _raises_db(
        db_session, "UPDATE disputes SET reason = 'changed' WHERE id = :d", d=dispute.id)
    assert "cannot be deleted" in _raises_db(
        db_session, "DELETE FROM disputes WHERE id = :d", d=dispute.id)


def test_resolved_dispute_is_final_and_closes_evidence(db_session, disputed):
    buyer, _, _, dispute = disputed
    admin = make_admin(db_session)
    db_session.add(DisputeDecision(dispute_id=dispute.id, admin_id=admin.id,
                                   outcome="REFUND", reason="r", reviewed_revision=1))
    db_session.execute(text("UPDATE disputes SET status = 'RESOLVED', resolved_at = now() "
                            "WHERE id = :d"), {"d": dispute.id})
    assert "resolved dispute is immutable" in _raises_db(
        db_session, "UPDATE disputes SET evidence_revision = 5 WHERE id = :d", d=dispute.id)
    assert "window is closed" in _raises_db(
        db_session, "INSERT INTO dispute_evidence (id, dispute_id, author_id, author_role, "
                    "explanation, revision, created_at) VALUES (:i, :d, :a, 'BUYER', 'late', "
                    "2, now())", i=uuid.uuid4(), d=dispute.id, a=buyer.id)
    assert "immutable" in _raises_db(
        db_session, "UPDATE dispute_decisions SET outcome = 'RELEASE' WHERE dispute_id = :d",
        d=dispute.id)
    assert _violates(db_session, DisputeDecision(
        dispute_id=dispute.id, admin_id=admin.id, outcome="RELEASE", reason="again",
        reviewed_revision=1)) == "uq_dispute_decisions_dispute_id"


def test_decision_checks(db_session, disputed):
    _, _, _, dispute = disputed
    admin = make_admin(db_session)
    base = dict(dispute_id=dispute.id, admin_id=admin.id, outcome="RELEASE", reason="r",
                reviewed_revision=1)
    assert _violates(db_session, DisputeDecision(**{**base, "reason": " "})) == \
        "ck_dispute_decisions_reason"
    assert _violates(db_session, DisputeDecision(**{**base, "outcome": "SPLIT"})) == \
        "ck_dispute_decisions_outcome"


def test_deferred_foreign_keys(db_session, disputed):
    buyer, _, escrow, _ = disputed
    assert _violates(db_session, EvidenceFile(
        escrow_id=escrow.id, dispute_evidence_id=uuid.uuid4(), original_filename="f",
        media_type="application/pdf", size_bytes=1, sha256="0" * 64, storage_key="k",
        uploaded_by=buyer.id)) == "fk_evidence_files_dispute_evidence_id_dispute_evidence"
    assert _violates(db_session, RefundProposal(
        escrow_id=escrow.id, proposer_id=buyer.id, proposer_role="BUYER", reason="r",
        status="INVALIDATED", invalidated_by_dispute_id=uuid.uuid4())) == \
        "fk_refund_proposals_invalidated_by_dispute_id_disputes"


def test_evidence_appended_with_revision(db_session, disputed):
    _, seller, _, dispute = disputed
    evidence = add_dispute_evidence_via_service(db_session, dispute, seller)
    db_session.refresh(dispute)
    assert (evidence.revision, dispute.evidence_revision) == (2, 2)
