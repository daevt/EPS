"""T108/T109/T111 — dispute service guards reached only by direct calls (defence in depth
behind the HTTP dependencies)."""

import pytest

from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.modules.disputes import service as disputes
from tests.factories import (
    admin_principal,
    force_state,
    make_admin,
    make_escrow,
    make_user,
    open_dispute_via_service,
    principal_for,
)


@pytest.fixture
def disputed(db_session):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    force_state(db_session, escrow, "HELD")
    return buyer, seller, escrow, open_dispute_via_service(db_session, escrow, buyer)


def test_non_participant_cannot_open_or_add_evidence(db_session, disputed):
    _, _, escrow, dispute = disputed
    stranger = principal_for(make_user(db_session))
    with pytest.raises(NotFound):
        disputes.open_dispute(db_session, escrow.id, stranger, "r", None, [])
    with pytest.raises(NotFound):
        disputes.add_evidence(db_session, dispute.id, stranger, "x", [])


def test_decide_requires_dispute_resolve(db_session, disputed):
    _, _, _, dispute = disputed
    admin = make_admin(db_session)
    with pytest.raises(Forbidden):
        disputes.decide(db_session, admin_principal(admin, ("AUDIT_VIEW",)), dispute.id,
                        "RELEASE", "r", 0)
    with pytest.raises(Forbidden):
        disputes.decide(db_session, principal_for(make_user(db_session)), dispute.id,
                        "RELEASE", "r", 0)


def test_decide_rejects_unknown_outcome(db_session, disputed):
    _, _, _, dispute = disputed
    with pytest.raises(ValidationFailed) as exc:
        disputes.decide(db_session, admin_principal(make_admin(db_session)), dispute.id,
                        "SPLIT", "r", 0)
    assert exc.value.code == "INVALID_OUTCOME"


def test_decide_rejected_when_payout_already_reserved(db_session, disputed):
    _, _, escrow, dispute = disputed
    force_state(db_session, escrow, "REFUND_PENDING")  # defensive: U5/U8 prevent this
    with pytest.raises(Conflict) as exc:
        disputes.decide(db_session, admin_principal(make_admin(db_session)), dispute.id,
                        "RELEASE", "r", 0)
    assert exc.value.code == "PAYOUT_RESERVED"


def test_unknown_dispute(db_session):
    import uuid

    with pytest.raises(NotFound):
        disputes.decide(db_session, admin_principal(make_admin(db_session)), uuid.uuid4(),
                        "RELEASE", "r", 0)
