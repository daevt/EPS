"""T114 — U5 Open Dispute: U5-AC1…AC5, FR-050, FR-051, AS-17."""

import threading

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.modules.audit.models import AuditLog
from app.modules.disputes.models import Dispute, DisputeEvidence
from app.modules.escrow import service as escrow_service
from app.modules.evidence.models import EvidenceFile
from app.modules.notifications.models import Notification
from app.modules.payments.models import PaymentAttempt
from app.modules.refunds.models import RefundProposal
from tests.factories import (
    EXE_BYTES,
    PDF_BYTES,
    PNG_BYTES,
    force_state,
    login,
    make_admin,
    make_escrow,
    make_merchant_client,
    make_user,
    open_dispute_via_service,
    principal_for,
    record_delivery_via_service,
)


@pytest.fixture
def setup(db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    force_state(db_session, escrow, "HELD")
    return buyer, seller, escrow


def _open(client, csrf, escrow, reason="Item never arrived", explanation=None, files=(),
          key="dispute-0001"):
    data = {"reason": reason}
    if explanation is not None:
        data["explanation"] = explanation
    return client.post(f"/api/v1/escrows/{escrow.id}/dispute", data=data,
                       files=[("files", f) for f in files],
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


@pytest.mark.parametrize("opener", ["buyer", "seller"])
@pytest.mark.parametrize("delivered", [False, True])
def test_open_dispute_holds_funds_and_blocks_actions(client, db_session, setup, opener,
                                                     delivered):
    buyer, seller, escrow = setup
    if delivered:
        record_delivery_via_service(db_session, escrow, seller)
    actor, counterpart = (buyer, seller) if opener == "buyer" else (seller, buyer)
    r = _open(client, login(client, actor), escrow)
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["status"], body["opener_role"], body["evidence_revision"]) == (
        "OPEN", opener.upper(), 0)
    detail = client.get(f"/api/v1/escrows/{escrow.id}").json()
    assert detail["state"] == ("DELIVERED" if delivered else "HELD")  # funds stay held
    assert detail["has_open_dispute"] is True
    assert detail["dispute"] == {"id": body["id"], "status": "OPEN"}
    assert detail["allowed_actions"] == ["SUBMIT_EVIDENCE"]
    assert db_session.scalars(select(Notification).where(
        Notification.recipient_id == counterpart.id,
        Notification.type == "DISPUTE_OPENED")).one()
    assert db_session.scalar(select(func.count()).select_from(PaymentAttempt)) == 0
    assert "DISPUTE_OPENED" in db_session.scalars(select(AuditLog.event_type).where(
        AuditLog.escrow_id == escrow.id)).all()


def test_pending_proposal_invalidated_atomically(client, db_session, setup):
    buyer, seller, escrow = setup
    csrf_s = login(client, seller)
    pid = client.post(f"/api/v1/escrows/{escrow.id}/refund-proposals",
                      json={"reason": "Cannot deliver"},
                      headers={"X-CSRF-Token": csrf_s, "Idempotency-Key": "propose-0001"}
                      ).json()["id"]
    r = _open(client, login(client, buyer), escrow)
    assert r.status_code == 201
    proposal = db_session.get(RefundProposal, pid)
    db_session.refresh(proposal)
    assert proposal.status == "INVALIDATED"
    assert str(proposal.invalidated_by_dispute_id) == r.json()["id"]
    events = db_session.scalars(select(AuditLog.event_type).where(
        AuditLog.escrow_id == escrow.id)).all()
    assert {"DISPUTE_OPENED", "REFUND_PROPOSAL_INVALIDATED"} <= set(events)
    # the invalidated proposal can no longer be accepted
    r = client.post(f"/api/v1/escrows/{escrow.id}/refund-proposals/{pid}/response",
                    json={"decision": "ACCEPT"},
                    headers={"X-CSRF-Token": client.cookies["eps_csrf"],
                             "Idempotency-Key": "respond-0001"})
    assert r.status_code == 409


def test_blocked_actions_return_blocked_by_dispute(client, db_session, setup):
    buyer, seller, escrow = setup
    open_dispute_via_service(db_session, escrow, buyer)
    csrf_s = login(client, seller)
    r = client.post(f"/api/v1/escrows/{escrow.id}/delivery", data={"explanation": "done"},
                    headers={"X-CSRF-Token": csrf_s, "Idempotency-Key": "deliver-0001"})
    assert r.status_code == 409 and r.json()["code"] == "BLOCKED_BY_DISPUTE"
    r = client.post(f"/api/v1/escrows/{escrow.id}/refund-proposals", json={"reason": "x"},
                    headers={"X-CSRF-Token": csrf_s, "Idempotency-Key": "propose-0001"})
    assert r.status_code == 409 and r.json()["code"] == "BLOCKED_BY_DISPUTE"


def test_release_blocked_by_dispute(client, db_session, setup):
    buyer, seller, escrow = setup
    record_delivery_via_service(db_session, escrow, seller)
    open_dispute_via_service(db_session, escrow, seller)
    r = client.post(f"/api/v1/escrows/{escrow.id}/release",
                    headers={"X-CSRF-Token": login(client, buyer),
                             "Idempotency-Key": "release-0001"})
    assert r.status_code == 409 and r.json()["code"] == "BLOCKED_BY_DISPUTE"


def test_opening_proof_is_revision_1(client, db_session, setup):  # AS-17
    buyer, _, escrow = setup
    r = _open(client, login(client, buyer), escrow, explanation="Photos of the empty box",
              files=[("box.png", PNG_BYTES), ("receipt.pdf", PDF_BYTES)])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["evidence_revision"] == 1
    (evidence,) = body["evidence"]
    assert (evidence["revision"], evidence["author_role"]) == (1, "BUYER")
    assert [f["filename"] for f in evidence["files"]] == ["box.png", "receipt.pdf"]
    download = client.get(evidence["files"][1]["download_url"])
    assert download.status_code == 200 and download.content == PDF_BYTES


def test_text_only_opening_proof(client, db_session, setup):
    buyer, _, escrow = setup
    r = _open(client, login(client, buyer), escrow, explanation="Seller stopped replying")
    assert r.json()["evidence_revision"] == 1 and r.json()["evidence"][0]["files"] == []


def test_invalid_opening_rejected_without_side_effects(client, db_session, setup):
    buyer, _, escrow = setup
    csrf = login(client, buyer)
    r = _open(client, csrf, escrow, explanation="proof",
              files=[("ok.pdf", PDF_BYTES), ("evil.pdf", EXE_BYTES)])
    assert r.status_code == 422 and r.json()["code"] == "FILE_TYPE_NOT_ALLOWED"
    r = _open(client, csrf, escrow, files=[("ok.pdf", PDF_BYTES)], key="dispute-0002")
    assert r.status_code == 422  # files need an explanation
    r = _open(client, csrf, escrow, reason="   ", key="dispute-0003")
    assert r.status_code == 422 and r.json()["code"] == "REASON_REQUIRED"
    assert db_session.scalar(select(func.count()).select_from(Dispute)) == 0
    assert db_session.scalar(select(func.count()).select_from(EvidenceFile)) == 0


def test_only_one_dispute_and_repeat_replays(client, db_session, setup):  # U5-AC2
    buyer, seller, escrow = setup
    csrf_b = login(client, buyer)
    first = _open(client, csrf_b, escrow)
    again = _open(client, csrf_b, escrow)
    assert again.headers.get("Idempotent-Replayed") == "true" and again.json() == first.json()
    r = _open(client, login(client, seller), escrow, key="dispute-0002")
    assert r.status_code == 409 and r.json()["code"] == "DISPUTE_EXISTS"
    assert db_session.scalar(select(func.count()).select_from(Dispute)) == 1


@pytest.mark.parametrize("state,code", [("AWAITING_SELLER", "INVALID_STATE"),
                                        ("AWAITING_FUNDING", "INVALID_STATE"),
                                        ("FUNDING_PENDING", "INVALID_STATE"),
                                        ("RELEASE_PENDING", "PAYOUT_RESERVED"),
                                        ("REFUND_PENDING", "PAYOUT_RESERVED"),
                                        ("RELEASED", "INVALID_STATE"),
                                        ("REFUNDED", "INVALID_STATE"),
                                        ("CANCELLED", "INVALID_STATE")])
def test_invalid_states(client, db_session, setup, state, code):  # U5-AC3
    buyer, _, escrow = setup
    force_state(db_session, escrow, state)
    r = _open(client, login(client, buyer), escrow)
    assert r.status_code == 409 and r.json()["code"] == code


def test_unauthorized_callers(client, db_session, setup):  # U5-AC4
    _, seller, escrow = setup
    assert _open(client, login(client, make_user(db_session)), escrow).status_code == 404
    r = _open(client, login(client, make_admin(db_session)), escrow)
    assert r.status_code == 403 and r.json()["code"] == "ADMIN_NOT_PARTICIPANT"
    client.cookies.clear()
    merchant, secret = make_merchant_client(db_session, seller=seller.user)
    r = client.post(f"/api/v1/escrows/{escrow.id}/dispute", data={"reason": "x"},
                    auth=(merchant.client_id, secret), headers={"Idempotency-Key": "k-000001"})
    assert r.status_code == 401
    assert db_session.scalar(select(func.count()).select_from(Dispute)) == 0


# ----------------------------------------------------------------------------- U5-AC5 race

@pytest.mark.concurrency
@pytest.mark.parametrize("rival", ["B4", "U8"])
def test_dispute_races_payout_first_commit_wins(committed_db, rival):
    from app.modules.disputes import service as disputes
    from app.modules.refunds import service as refunds

    with Session(committed_db) as s:
        buyer, seller = make_user(s), make_user(s)
        escrow = make_escrow(s, buyer=buyer, seller=seller)
        force_state(s, escrow, "HELD")
        record_delivery_via_service(s, escrow, seller)
        proposal = (refunds.propose(s, escrow.id, principal_for(seller), "cannot finish")
                    if rival == "U8" else None)
        buyer_p = principal_for(buyer)
        s.commit()
        escrow_id, proposal_id = escrow.id, proposal.id if proposal else None

    barrier = threading.Barrier(2)
    outcomes: dict[str, str] = {}

    def run(name, fn):
        barrier.wait(5)
        with Session(committed_db) as s:
            try:
                fn(s)
                s.commit()
                outcomes[name] = "OK"
            except Conflict as exc:
                s.rollback()
                outcomes[name] = exc.code

    def payout(s):
        if rival == "B4":
            escrow_service.confirm_release(s, escrow_id, buyer_p)
        else:
            refunds.respond(s, escrow_id, proposal_id, buyer_p, "ACCEPT")

    def dispute(s):
        disputes.open_dispute(s, escrow_id, buyer_p, "race", None, [])

    threads = [threading.Thread(target=run, args=("payout", payout)),
               threading.Thread(target=run, args=("dispute", dispute))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)

    assert sorted(outcomes.values()).count("OK") == 1, outcomes
    with Session(committed_db) as s:
        state = escrow_service.get(s, escrow_id).state
        disputes_count = s.scalar(select(func.count()).select_from(Dispute))
        attempts = s.scalar(select(func.count()).select_from(PaymentAttempt))
    if outcomes["dispute"] == "OK":
        assert outcomes["payout"] in ("BLOCKED_BY_DISPUTE", "PROPOSAL_NOT_PENDING")
        assert (state, disputes_count, attempts) == ("DELIVERED", 1, 0)
    else:
        assert outcomes["dispute"] == "PAYOUT_RESERVED"
        assert state in ("RELEASE_PENDING", "REFUND_PENDING")
        assert (disputes_count, attempts) == (0, 1)


def test_opening_evidence_rows(db_session, setup):
    buyer, _, escrow = setup
    dispute = open_dispute_via_service(db_session, escrow, buyer, explanation="see file",
                                       files=[("a.pdf", PDF_BYTES)])
    (evidence,) = db_session.scalars(select(DisputeEvidence).where(
        DisputeEvidence.dispute_id == dispute.id)).all()
    assert evidence.revision == 1
    f = db_session.scalars(select(EvidenceFile).where(
        EvidenceFile.dispute_evidence_id == evidence.id)).one()
    assert f.escrow_id == escrow.id and f.delivery_id is None
