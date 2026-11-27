"""T115 — U6 Submit Dispute Evidence: U6-AC1…AC7, FR-052, AS-4; dispute view (T110)."""

import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from app.modules.audit.models import AuditLog
from app.modules.disputes import service as disputes
from app.modules.disputes.models import DisputeEvidence
from app.modules.evidence.models import EvidenceFile
from tests.factories import (
    EXE_BYTES,
    PDF_BYTES,
    PNG_BYTES,
    admin_principal,
    force_state,
    login,
    make_admin,
    make_escrow,
    make_merchant_client,
    make_user,
    open_dispute_via_service,
)


@pytest.fixture
def disputed(db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    force_state(db_session, escrow, "HELD")
    dispute = open_dispute_via_service(db_session, escrow, buyer)
    return buyer, seller, escrow, dispute


def _submit(client, csrf, dispute, explanation="Chat log attached", files=(),
            key="evidence-0001"):
    return client.post(f"/api/v1/disputes/{dispute.id}/evidence",
                       data={"explanation": explanation},
                       files=[("files", f) for f in files],
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


def _count(db_session, model):
    return db_session.scalar(select(func.count()).select_from(model))


def test_both_parties_append_and_revision_increments(client, db_session, disputed):
    buyer, seller, _, dispute = disputed
    r1 = _submit(client, login(client, seller), dispute, files=[("log.png", PNG_BYTES)])
    assert r1.status_code == 201, r1.text
    assert (r1.json()["revision"], r1.json()["author_role"]) == (1, "SELLER")
    assert r1.json()["files"][0]["filename"] == "log.png"
    r2 = _submit(client, login(client, buyer), dispute, explanation="My reply")
    assert (r2.json()["revision"], r2.json()["author_role"]) == (2, "BUYER")
    view = client.get(f"/api/v1/disputes/{dispute.id}").json()
    assert view["evidence_revision"] == 2
    assert [e["revision"] for e in view["evidence"]] == [1, 2]
    events = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "DISPUTE_EVIDENCE_ADDED")).all()
    assert sorted(e.details["revision"] for e in events) == [1, 2]
    assert all(e.actor_id for e in events)


def test_evidence_visible_to_both_parties_and_dispute_admin(client, db_session, disputed,
                                                            frozen_clock):
    buyer, seller, _, dispute = disputed
    _submit(client, login(client, seller), dispute, files=[("proof.pdf", PDF_BYTES)])
    file_url = client.get(f"/api/v1/disputes/{dispute.id}").json()["evidence"][0][
        "files"][0]["download_url"]
    login(client, buyer)
    assert client.get(f"/api/v1/disputes/{dispute.id}").status_code == 200
    assert client.get(file_url).content == PDF_BYTES
    frozen_clock.advance(seconds=30)
    login(client, make_admin(db_session, permissions=("DISPUTE_RESOLVE",)))
    assert client.get(f"/api/v1/disputes/{dispute.id}").json()["evidence_revision"] == 1
    assert client.get(file_url).status_code == 200


def test_closed_after_decision(client, db_session, disputed):  # U6-AC2
    _, seller, _, dispute = disputed
    disputes.decide(db_session, admin_principal(make_admin(db_session)), dispute.id,
                    "REFUND", "Seller did not deliver", 0)
    r = _submit(client, login(client, seller), dispute)
    assert r.status_code == 409 and r.json()["code"] == "DISPUTE_CLOSED"
    assert _count(db_session, DisputeEvidence) == 0


def test_invalid_file_rejects_whole_submission(client, db_session, disputed):  # U6-AC3/AC6
    _, seller, _, dispute = disputed
    csrf = login(client, seller)
    r = _submit(client, csrf, dispute, files=[("a.pdf", PDF_BYTES), ("b.pdf", EXE_BYTES)])
    assert r.status_code == 422 and r.json()["code"] == "FILE_TYPE_NOT_ALLOWED"
    r = _submit(client, csrf, dispute, files=[("a.pdf", PDF_BYTES)] * 6, key="evidence-0002")
    assert r.status_code == 422 and r.json()["code"] == "TOO_MANY_FILES"
    r = _submit(client, csrf, dispute, explanation="  ", key="evidence-0003")
    assert r.status_code == 422
    assert (_count(db_session, DisputeEvidence), _count(db_session, EvidenceFile)) == (0, 0)


def test_non_participants_rejected(client, db_session, disputed, frozen_clock):  # U6-AC3
    _, seller, _, dispute = disputed
    assert _submit(client, login(client, make_user(db_session)), dispute).status_code == 404
    assert client.get(f"/api/v1/disputes/{dispute.id}").status_code == 404
    frozen_clock.advance(seconds=30)
    r = _submit(client, login(client, make_admin(db_session)), dispute)
    assert r.status_code == 403 and r.json()["code"] == "ADMIN_NOT_PARTICIPANT"
    assert db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "ACCESS_DENIED")).first() is not None


def test_unknown_dispute_is_404(client, db_session, disputed):
    _, seller, _, _ = disputed
    csrf = login(client, seller)
    r = client.post(f"/api/v1/disputes/{uuid.uuid4()}/evidence", data={"explanation": "x"},
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "evidence-0009"})
    assert r.status_code == 404
    assert client.get(f"/api/v1/disputes/{uuid.uuid4()}").status_code == 404


def test_admin_without_dispute_resolve_cannot_view(client, db_session, disputed):
    _, _, _, dispute = disputed
    login(client, make_admin(db_session, permissions=("AUDIT_VIEW",)))
    assert client.get(f"/api/v1/disputes/{dispute.id}").status_code == 404


def test_repeat_returns_original_receipt(client, db_session, disputed):  # U6-AC4
    _, seller, _, dispute = disputed
    csrf = login(client, seller)
    first = _submit(client, csrf, dispute)
    again = _submit(client, csrf, dispute)
    assert again.headers.get("Idempotent-Replayed") == "true" and again.json() == first.json()
    assert _count(db_session, DisputeEvidence) == 1


def test_evidence_is_immutable(db_session, disputed):  # U6-AC5
    _, seller, _, dispute = disputed
    from tests.factories import add_dispute_evidence_via_service

    evidence = add_dispute_evidence_via_service(db_session, dispute, seller)
    with pytest.raises(DBAPIError), db_session.begin_nested():
        evidence.explanation = "rewritten"
        db_session.flush()
    with pytest.raises(DBAPIError), db_session.begin_nested():
        db_session.delete(evidence)
        db_session.flush()


def test_file_access_denied_to_merchant_and_strangers(client, db_session, disputed):  # AC7
    _, seller, _, dispute = disputed
    _submit(client, login(client, seller), dispute, files=[("proof.pdf", PDF_BYTES)])
    f = db_session.scalars(select(EvidenceFile)).one()
    login(client, make_user(db_session))
    assert client.get(f"/api/v1/files/{f.id}").status_code == 404
    client.cookies.clear()
    assert client.get(f"/api/v1/files/{f.id}").status_code == 401
    merchant, secret = make_merchant_client(db_session, seller=seller.user)
    assert client.get(f"/api/v1/files/{f.id}", auth=(merchant.client_id, secret)
                      ).status_code == 401
    assert client.get(f"/api/v1/disputes/{dispute.id}", auth=(merchant.client_id, secret)
                      ).status_code == 401
