"""T106 — evidence download access control (FR-088)."""

import uuid

import pytest
from sqlalchemy import select

from app.modules.audit.models import AuditLog
from app.modules.evidence.models import EvidenceFile
from tests.factories import (
    PDF_BYTES,
    force_state,
    login,
    make_admin,
    make_escrow,
    make_merchant_client,
    make_user,
    record_delivery_via_service,
)


@pytest.fixture
def stored(db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    force_state(db_session, escrow, "HELD")
    record_delivery_via_service(db_session, escrow, seller, [("proof.pdf", PDF_BYTES)])
    f = db_session.scalars(select(EvidenceFile).where(EvidenceFile.escrow_id == escrow.id)).one()
    return buyer, seller, f


@pytest.mark.parametrize("who", ["buyer", "seller"])
def test_participants_can_download(client, db_session, stored, who):
    buyer, seller, f = stored
    login(client, buyer if who == "buyer" else seller)
    r = client.get(f"/api/v1/files/{f.id}")
    assert r.status_code == 200 and r.content == PDF_BYTES
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("attachment;")
    assert r.headers["x-content-type-options"] == "nosniff"


def test_stranger_gets_404_and_denial_is_audited(client, db_session, stored):
    _, _, f = stored
    login(client, make_user(db_session))
    assert client.get(f"/api/v1/files/{f.id}").status_code == 404
    assert client.get(f"/api/v1/files/{uuid.uuid4()}").status_code == 404
    assert db_session.scalars(select(AuditLog).where(AuditLog.event_type == "ACCESS_DENIED"))


def test_admin_needs_dispute_resolve(client, db_session, stored, frozen_clock):
    _, _, f = stored
    login(client, make_admin(db_session, permissions=("AUDIT_VIEW",)))
    assert client.get(f"/api/v1/files/{f.id}").status_code == 404
    frozen_clock.advance(seconds=30)
    login(client, make_admin(db_session, permissions=("DISPUTE_RESOLVE",)))
    assert client.get(f"/api/v1/files/{f.id}").status_code == 200


def test_merchant_credentials_and_anonymous_rejected(client, db_session, stored):
    _, seller, f = stored
    merchant, secret = make_merchant_client(db_session, seller=seller.user)
    assert client.get(f"/api/v1/files/{f.id}", auth=(merchant.client_id, secret)
                      ).status_code == 401
    assert client.get(f"/api/v1/files/{f.id}").status_code == 401
