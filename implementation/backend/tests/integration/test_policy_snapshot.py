"""T061 — snapshot captured at B1; later policy versions never change existing snapshots."""

import uuid

from sqlalchemy import select

from app.modules.policy import service as policy
from app.modules.policy.models import PolicySnapshot, PolicyVersion
from tests.factories import make_escrow


def test_initial_policy_defaults(db_session):
    current = policy.current(db_session)
    assert (current.version, current.goods_evidence_required,
            current.services_evidence_required) == (1, False, True)


def test_snapshot_copies_current_version(db_session):
    escrow = make_escrow(db_session, transaction_type="SERVICES")
    snap = policy.snapshot_for(db_session, escrow.id)
    current = policy.current(db_session)
    assert snap.policy_version_id == current.id
    assert (snap.goods_evidence_required, snap.services_evidence_required) == (False, True)
    assert policy.evidence_required(snap, "SERVICES") is True
    assert policy.evidence_required(snap, "GOODS") is False


def test_new_version_applies_only_to_new_escrows(db_session):
    old = make_escrow(db_session)
    db_session.add(PolicyVersion(id=uuid.uuid4(), version=2, goods_evidence_required=True,
                                 services_evidence_required=True, change_reason="tighten"))
    db_session.flush()
    new = make_escrow(db_session)
    old_snap = policy.snapshot_for(db_session, old.id)
    new_snap = policy.snapshot_for(db_session, new.id)
    assert policy.evidence_required(old_snap, "GOODS") is False
    assert policy.evidence_required(new_snap, "GOODS") is True
    assert policy.version_number(db_session, old_snap.policy_version_id) == 1
    assert policy.version_number(db_session, new_snap.policy_version_id) == 2
    assert len(db_session.scalars(select(PolicySnapshot)).all()) == 2
