"""T117–T121 — admin service guards and audit-trail masking reached only by direct calls."""

import uuid

import pytest

from app.core.errors import Conflict, Forbidden, ValidationFailed
from app.modules.admin import audit_trail_service as trail
from app.modules.admin import reconciliation_service as reconciliation
from app.modules.admin import service as admin_service
from app.modules.audit import service as audit
from app.modules.payments import confirmation
from app.modules.payments.models import PaymentAttempt
from tests.factories import (
    admin_principal,
    force_state,
    make_admin,
    make_escrow,
    make_user,
    principal_for,
    record_delivery_via_service,
    result_for,
)


def test_mask_text_and_identifiers():
    assert trail.mask_text("contact buyer.one@demo.local now") == "contact b***@demo.local now"
    assert trail._mask_identifier("plainlogin") == "p***"
    assert trail._mask_identifier("") == "***"


def test_actor_display_variants(db_session):
    user = make_user(db_session, login="carol@demo.local")
    cache: dict[str, str] = {}
    show = lambda t, i: trail._actor_display(db_session, t, i, cache)  # noqa: E731
    assert show("SYSTEM", None) == "SYSTEM"
    assert show("USER", str(user.id)) == "USER:c***@demo.local"
    assert show("USER", str(user.id)) == "USER:c***@demo.local"  # cached
    assert show("USER", "not-a-uuid") == "USER:unknown"
    assert show("ADMIN", str(uuid.uuid4())) == "ADMIN:unknown"
    assert show("MERCHANT", "0f2c-1234-abcd") == "MERCHANT:***abcd"
    assert show("PROVIDER", "BANK") == "PROVIDER:BANK"
    assert show("GUEST", "someone@else.org") == "GUEST:s***@else.org"


def test_details_are_resanitized_and_masked(db_session):
    audit.record(db_session, actor_type="SYSTEM", event_type="TEST_EVENT",
                 details={"note": "mail x.y@demo.local", "nested": [{"k": "a@b.co"}], "n": 1})
    page = trail.events_page(db_session, escrow_reference=None, occurred_from=None,
                             occurred_to=None, event_type="TEST_EVENT", cursor=None, limit=10)
    (item,) = page["items"]
    assert item["details"] == {"note": "mail x***@demo.local", "nested": [{"k": "a***@b.co"}],
                               "n": 1}


def test_publish_policy_requires_permission(db_session):
    with pytest.raises(Forbidden):
        admin_service.publish_policy(db_session, admin_principal(make_admin(db_session),
                                                                 ("AUDIT_VIEW",)),
                                     base_version=1, goods=True, services=True, reason="r")


def test_reconciliation_requires_permission(db_session):
    with pytest.raises(Forbidden):
        reconciliation.retry_payout(db_session, principal_for(make_user(db_session)),
                                    uuid.uuid4(), "r")


def test_policy_reason_too_long(db_session):
    from app.modules.policy import service as policy

    with pytest.raises(ValidationFailed):
        policy.publish(db_session, admin_id=make_admin(db_session).id, base_version=1,
                       goods=True, services=True, reason="x" * 1001)


def test_retry_rejected_when_escrow_no_longer_awaits_payout(db_session, fake_providers):
    from app.modules.escrow import service as escrow_service

    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller)
    force_state(db_session, escrow, "HELD")
    record_delivery_via_service(db_session, escrow, seller)
    _, attempt_id = escrow_service.confirm_release(db_session, escrow.id, principal_for(buyer))
    attempt = db_session.get(PaymentAttempt, attempt_id)
    confirmation.apply(db_session, result_for(attempt, "FAILED"))
    force_state(db_session, escrow, "REFUND_PENDING")  # defensive: cannot happen via code
    with pytest.raises(Conflict) as exc:
        reconciliation.retry_payout(db_session, admin_principal(make_admin(db_session),
                                                                ("RECONCILE",)),
                                    attempt_id, "retry")
    assert exc.value.code == "RETRY_NOT_ALLOWED"
