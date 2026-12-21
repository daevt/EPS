"""T102 — S2 Record Delivery/Service Completion: S2-AC1…AC8, FR-014."""

import uuid

import pytest
from sqlalchemy import func, select

from app.modules.audit.models import AuditLog
from app.modules.evidence.models import EvidenceFile
from app.modules.notifications.models import Notification
from app.modules.payments.models import PaymentAttempt
from app.modules.policy.models import PolicyVersion
from app.modules.refunds.models import RefundProposal
from tests.factories import (
    EXE_BYTES,
    PDF_BYTES,
    PNG_BYTES,
    force_state,
    login,
    make_escrow,
    make_user,
)


@pytest.fixture
def parties(db_session):
    return make_user(db_session), make_user(db_session)


def _held(db_session, buyer, seller, transaction_type="GOODS"):
    escrow = make_escrow(db_session, buyer=buyer, seller=seller,
                         transaction_type=transaction_type)
    force_state(db_session, escrow, "HELD")
    return escrow


def _deliver(client, csrf, escrow, files=(), explanation="Delivered to buyer's address",
             key="deliver-0001"):
    return client.post(f"/api/v1/escrows/{escrow.id}/delivery",
                       data={"explanation": explanation},
                       files=[("files", f) for f in files],
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


def test_goods_text_only_delivery_under_v1(client, db_session, parties):
    buyer, seller = parties
    escrow = _held(db_session, buyer, seller)
    r = _deliver(client, login(client, seller), escrow)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["state"] == "DELIVERED"
    assert body["delivery"]["description"] == "Delivered to buyer's address"
    assert body["delivery"]["files"] == []
    note = db_session.scalars(select(Notification).where(
        Notification.recipient_id == buyer.id)).one()
    assert note.type == "DELIVERY_RECORDED"
    assert "DELIVERY_RECORDED" in db_session.scalars(select(AuditLog.event_type).where(
        AuditLog.escrow_id == escrow.id)).all()


def test_services_requires_evidence(client, db_session, parties):
    buyer, seller = parties
    escrow = _held(db_session, buyer, seller, "SERVICES")
    csrf = login(client, seller)
    r = _deliver(client, csrf, escrow)
    assert r.status_code == 422 and r.json()["code"] == "EVIDENCE_REQUIRED"
    r = _deliver(client, csrf, escrow, files=[("report.pdf", PDF_BYTES, "application/pdf")],
                 key="deliver-0002")
    assert r.status_code == 200
    files = r.json()["delivery"]["files"]
    assert files[0]["filename"] == "report.pdf" and files[0]["media_type"] == "application/pdf"
    assert files[0]["download_url"] == f"/api/v1/files/{files[0]['id']}"


def test_captured_snapshot_not_current_policy(client, db_session, parties):
    buyer, seller = parties
    escrow = _held(db_session, buyer, seller)  # captured v1: GOODS evidence optional
    db_session.add(PolicyVersion(id=uuid.uuid4(), version=2, goods_evidence_required=True,
                                 services_evidence_required=True, change_reason="tighten"))
    db_session.flush()
    assert _deliver(client, login(client, seller), escrow).status_code == 200


def test_blocked_by_pending_refund_proposal(client, db_session, parties):
    buyer, seller = parties
    escrow = _held(db_session, buyer, seller)
    db_session.add(RefundProposal(escrow_id=escrow.id, proposer_id=buyer.id,
                                  proposer_role="BUYER", reason="r", status="PENDING"))
    db_session.flush()
    r = _deliver(client, login(client, seller), escrow)
    assert r.status_code == 409 and r.json()["code"] == "BLOCKED_BY_PROPOSAL"


@pytest.mark.parametrize("state,code", [("FUNDING_PENDING", "INVALID_STATE"),
                                        ("DELIVERED", "INVALID_STATE"),
                                        ("RELEASE_PENDING", "PAYOUT_RESERVED")])
def test_wrong_state(client, db_session, parties, state, code):
    buyer, seller = parties
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    force_state(db_session, escrow, state)
    r = _deliver(client, login(client, seller), escrow)
    assert r.status_code == 409 and r.json()["code"] == code


def test_buyer_cannot_record_and_stranger_404(client, db_session, parties):
    buyer, seller = parties
    escrow = _held(db_session, buyer, seller)
    r = _deliver(client, login(client, buyer), escrow)
    assert r.status_code == 403 and r.json()["code"] == "NOT_SELLER"
    assert _deliver(client, login(client, make_user(db_session)), escrow).status_code == 404


def test_repeat_replays_and_second_delivery_rejected(client, db_session, parties):
    buyer, seller = parties
    escrow = _held(db_session, buyer, seller)
    csrf = login(client, seller)
    files = [("p.png", PNG_BYTES, "image/png")]
    first = _deliver(client, csrf, escrow, files=files)
    again = _deliver(client, csrf, escrow, files=files)
    assert again.headers.get("Idempotent-Replayed") == "true" and again.json() == first.json()
    other = _deliver(client, csrf, escrow, files=files, key="deliver-0003")
    assert other.status_code == 409


def test_invalid_file_rejects_whole_submission(client, db_session, parties):
    buyer, seller = parties
    escrow = _held(db_session, buyer, seller, "SERVICES")
    r = _deliver(client, login(client, seller), escrow,
                 files=[("ok.pdf", PDF_BYTES, "application/pdf"),
                        ("evil.pdf", EXE_BYTES, "application/pdf")])
    assert r.status_code == 422 and r.json()["code"] == "FILE_TYPE_NOT_ALLOWED"
    assert db_session.scalar(select(func.count()).select_from(EvidenceFile)) == 0
    db_session.refresh(escrow)
    assert escrow.state == "HELD"


def test_delivery_never_moves_money(client, db_session, parties):
    buyer, seller = parties
    escrow = _held(db_session, buyer, seller)
    _deliver(client, login(client, seller), escrow)
    assert db_session.scalar(select(func.count()).select_from(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id)) == 0


def test_buyer_sees_confirm_release_after_delivery(client, db_session, parties):
    buyer, seller = parties
    escrow = _held(db_session, buyer, seller)
    _deliver(client, login(client, seller), escrow)
    login(client, buyer)
    actions = client.get(f"/api/v1/escrows/{escrow.id}").json()["allowed_actions"]
    assert actions == ["CONFIRM_RELEASE", "PROPOSE_REFUND", "OPEN_DISPUTE"]
