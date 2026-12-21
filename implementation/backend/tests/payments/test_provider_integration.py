"""T082 — real adapters <-> live simulated providers (real HTTP, real timeouts) <-> EPS
callbacks. Covers contracts/payment-providers.md §4 end to end."""

import pytest
from sqlalchemy import select

from app.modules.escrow.models import Escrow
from app.modules.payments import confirmation
from app.modules.payments import service as payments
from app.modules.payments.models import PaymentAttempt, ReconciliationFlag
from app.modules.payments.providers import registry
from app.modules.payments.providers.base import PaymentInstruction, ProviderKind, UnsupportedKind
from tests.factories import force_state, login, make_escrow, make_user

pytestmark = pytest.mark.slow


@pytest.fixture
def funded_by_api(client, db_session, live_providers):
    """Return a function that funds a fresh escrow through the real B3 endpoint."""
    def _fund(provider="BANK"):
        buyer = make_user(db_session)
        escrow = make_escrow(db_session, buyer=buyer, state="AWAITING_FUNDING")
        csrf = login(client, buyer)
        r = client.post(f"/api/v1/escrows/{escrow.id}/funding",
                        json={"provider": provider, "terms_confirmed": True},
                        headers={"X-CSRF-Token": csrf, "Idempotency-Key": f"fund-{escrow.id}"})
        assert r.status_code == 202, r.text
        attempt = db_session.scalars(select(PaymentAttempt).where(
            PaymentAttempt.escrow_id == escrow.id)).one()
        return escrow, attempt
    return _fund


def _iid(control, reference):
    return next(i["id"] for i in control.get("/control/instructions").json()
                if i["eps_reference"] == reference)


def _refresh(db_session, *objs):
    for o in objs:
        db_session.refresh(o)


def test_dispatch_then_success_callback_holds_funds(db_session, live_providers, funded_by_api):
    escrow, attempt = funded_by_api("BANK")
    _refresh(db_session, attempt)
    assert attempt.status == "PENDING" and attempt.provider_ref.startswith("BANK-")
    out = live_providers.post(f"/control/instructions/{_iid(live_providers, attempt.reference)}"
                              "/succeed").json()
    assert out["callback"]["status_code"] == 200
    assert out["callback"]["response"]["outcome"] == "APPLIED"
    _refresh(db_session, escrow, attempt)
    assert (escrow.state, attempt.status) == ("HELD", "SUCCEEDED")
    assert escrow.funding_source_ref == attempt.counterparty_ref


def test_gateway_funding_records_token_source(db_session, live_providers, funded_by_api):
    escrow, attempt = funded_by_api("GATEWAY")
    live_providers.post(f"/control/instructions/{_iid(live_providers, attempt.reference)}"
                        "/succeed")
    _refresh(db_session, escrow)
    assert escrow.funding_provider == "GATEWAY"
    assert escrow.funding_source_ref.startswith("SIM-GW-TOK-")


def test_timeout_is_unknown_then_late_callback_applies_once(db_session, live_providers,
                                                            funded_by_api):
    live_providers.put("/control/providers/bank/dispatch-mode", json={"mode": "TIMEOUT"})
    try:
        escrow, attempt = funded_by_api("BANK")
    finally:
        live_providers.put("/control/providers/bank/dispatch-mode", json={"mode": "NORMAL"})
    _refresh(db_session, escrow, attempt)
    assert (attempt.status, escrow.state) == ("UNKNOWN", "FUNDING_PENDING")  # never FAILED
    iid = _iid(live_providers, attempt.reference)  # the provider DID receive it
    held = live_providers.post(f"/control/instructions/{iid}/succeed?hold=true").json()
    assert held["held"] is True
    _refresh(db_session, escrow)
    assert escrow.state == "FUNDING_PENDING"
    late = live_providers.post(f"/control/instructions/{iid}/deliver-held").json()
    assert late["callback"]["response"]["outcome"] == "APPLIED"
    again = live_providers.post(f"/control/instructions/{iid}/resend").json()
    assert again["callback"]["response"]["outcome"] == "DUPLICATE"
    new_id = live_providers.post(f"/control/instructions/{iid}/resend-new-id").json()
    assert new_id["callback"]["response"]["outcome"] == "DUPLICATE"
    _refresh(db_session, escrow)
    assert escrow.state == "HELD"


def test_mismatch_and_contradiction_are_flagged(db_session, live_providers, funded_by_api):
    escrow, attempt = funded_by_api("BANK")
    iid = _iid(live_providers, attempt.reference)
    mm = live_providers.post(f"/control/instructions/{iid}/send-mismatch").json()
    assert mm["callback"]["response"]["outcome"] == "MISMATCH"
    live_providers.post(f"/control/instructions/{iid}/fail")
    contra = live_providers.post(f"/control/instructions/{iid}/send-contradiction").json()
    assert contra["callback"]["response"]["outcome"] == "CONTRADICTION"
    _refresh(db_session, escrow)
    assert escrow.state == "AWAITING_FUNDING" and escrow.funding_source_ref is None
    reasons = {f.reason for f in db_session.scalars(select(ReconciliationFlag))}
    assert {"MISMATCH", "CONTRADICTION"} <= reasons


def test_wrong_signature_is_401_and_grouped(db_session, live_providers, funded_by_api):
    escrow, attempt = funded_by_api("BANK")
    iid = _iid(live_providers, attempt.reference)
    for _ in range(3):
        out = live_providers.post(f"/control/instructions/{iid}/send-wrong-signature").json()
        assert out["callback"]["status_code"] == 401
    flags = db_session.scalars(select(ReconciliationFlag).where(
        ReconciliationFlag.reason == "UNAUTHENTICATED")).all()
    assert len(flags) == 1 and flags[0].occurrence_count == 3
    _refresh(db_session, escrow)
    assert escrow.state == "FUNDING_PENDING"


def test_gateway_release_refused_before_http(live_providers):
    adapter = registry.get_adapter("GATEWAY")
    with pytest.raises(UnsupportedKind):
        adapter.dispatch(PaymentInstruction("PAY-X", ProviderKind.RELEASE, 1000, "VND",
                                            "SIM-BANK-000000000001", "http://x"))
    assert live_providers.get("/control/instructions").json() == []


def test_not_found_voids_reference_so_late_dispatch_never_executes(db_session, live_providers):
    escrow = make_escrow(db_session)
    force_state(db_session, escrow, "DELIVERED")
    attempt = payments.reserve_release(db_session, escrow, trigger="B4", actor_type="USER",
                                       actor_id=escrow.buyer_id)
    force_state(db_session, escrow, "RELEASE_PENDING")
    db_session.flush()
    # Status query before the instruction ever reached the provider.
    result = registry.get_adapter("BANK").query_status(attempt.reference)
    assert result.status == "NOT_FOUND" and result.signature_valid
    assert confirmation.apply(db_session, result) == "NON_FINAL"  # young: within grace
    # The original instruction now arrives late: rejected, never executed.
    outcome = payments.dispatch_after_commit(db_session, attempt.id)
    assert outcome.status == "UNKNOWN" and "409" in outcome.detail
    assert live_providers.get("/control/instructions").json() == []
    _refresh(db_session, attempt)
    assert attempt.status == "UNKNOWN"
    assert db_session.get(Escrow, escrow.id).state == "RELEASE_PENDING"


def test_query_unavailable_when_provider_down(db_session):
    from app.modules.payments.providers.bank import BankAdapter
    from app.modules.payments.providers.base import QueryUnavailable

    dead = BankAdapter(base_url="http://127.0.0.1:1/bank", secret="x", timeout=0.5, max_age=300)
    assert isinstance(dead.query_status("PAY-1"), QueryUnavailable)
    out = dead.dispatch(PaymentInstruction("PAY-1", ProviderKind.FUNDING, 1, "VND", None, "u"))
    assert out.status == "UNKNOWN"
