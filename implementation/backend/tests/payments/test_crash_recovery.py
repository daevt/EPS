"""T087 — restart safety (spec FR-083, FR-032; analysis H4).

A process stop between committing an attempt and dispatching it must never lead to a
duplicate transfer. Uses the live simulated providers.
"""

import pytest
from sqlalchemy import func, select

from app.db import transaction
from app.modules.escrow import service as escrow_service
from app.modules.escrow import state_machine
from app.modules.payments import confirmation, sweeper
from app.modules.payments import service as payments
from app.modules.payments.models import PaymentAttempt
from app.modules.payments.providers import registry
from app.modules.payments.providers.base import PaymentInstruction, ProviderKind
from tests.factories import force_state, login, make_escrow, make_user

pytestmark = pytest.mark.slow


def _successes(db_session, escrow, kind):
    return db_session.scalar(select(func.count()).select_from(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id, PaymentAttempt.kind == kind,
        PaymentAttempt.status == "SUCCEEDED"))


def _instructions(control):
    return control.get("/control/instructions").json()


def _original_instruction(attempt):
    return PaymentInstruction(attempt.reference, ProviderKind(attempt.kind), attempt.amount_vnd,
                              "VND", attempt.counterparty_ref,
                              registry.callback_url(attempt.provider))


def test_funding_crash_before_dispatch(client, db_session, live_providers, frozen_clock,
                                       monkeypatch):
    buyer = make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, state="AWAITING_FUNDING")
    csrf = login(client, buyer)
    headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "crash-fund-01"}
    body = {"provider": "BANK", "terms_confirmed": True}

    def crash(*_a, **_kw):
        raise RuntimeError("process stopped before dispatch")

    monkeypatch.setattr(escrow_service, "dispatch_attempt", crash)
    with pytest.raises(RuntimeError):
        client.post(f"/api/v1/escrows/{escrow.id}/funding", json=body, headers=headers)
    monkeypatch.undo()

    attempt = db_session.scalars(select(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id)).one()
    assert attempt.status == "PENDING" and _instructions(live_providers) == []

    # Replaying the same request returns the stored response and does NOT dispatch.
    replay = client.post(f"/api/v1/escrows/{escrow.id}/funding", json=body, headers=headers)
    assert replay.status_code == 202 and replay.headers["Idempotent-Replayed"] == "true"
    assert _instructions(live_providers) == []

    # The sweeper surfaces the stuck attempt as UNKNOWN.
    frozen_clock.advance(seconds=121)
    assert sweeper.run_once(db_session) == 1
    db_session.refresh(attempt)
    assert attempt.status == "UNKNOWN"

    # Admin status query: provider never received it -> NOT_FOUND after timeout + grace.
    result = registry.get_adapter("BANK").query_status(attempt.reference)
    assert result.status == "NOT_FOUND"
    assert confirmation.apply(db_session, result) == "APPLIED"
    db_session.refresh(attempt)
    db_session.refresh(escrow)
    assert (attempt.status, escrow.state) == ("FAILED", "AWAITING_FUNDING")

    # A late delivery of the original instruction is rejected by the provider.
    late = registry.get_adapter("BANK").dispatch(_original_instruction(attempt))
    assert late.status == "UNKNOWN" and "409" in late.detail
    assert _instructions(live_providers) == []

    # The Buyer funds again; exactly one successful funding results.
    frozen_clock.advance(seconds=30)
    csrf = login(client, buyer)
    r = client.post(f"/api/v1/escrows/{escrow.id}/funding", json=body,
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "crash-fund-02"})
    assert r.status_code == 202
    new_ref = r.json()["payment_status"]["current_attempt"]["reference"]
    iid = next(i["id"] for i in _instructions(live_providers) if i["eps_reference"] == new_ref)
    live_providers.post(f"/control/instructions/{iid}/succeed")
    db_session.refresh(escrow)
    assert escrow.state == "HELD" and _successes(db_session, escrow, "FUNDING") == 1


def test_release_crash_before_dispatch_then_single_retry(db_session, live_providers,
                                                         frozen_clock):
    escrow = make_escrow(db_session)
    force_state(db_session, escrow, "DELIVERED")
    with transaction(db_session):
        locked = escrow_service.lock_escrow(db_session, escrow.id)
        original = payments.reserve_release(db_session, locked, trigger="B4",
                                            actor_type="USER", actor_id=escrow.buyer_id)
        state_machine.apply(db_session, locked, "B4", actor_type="USER",
                            actor_id=escrow.buyer_id)
    # --- crash: dispatch never happens ---
    frozen_clock.advance(seconds=121)
    sweeper.run_once(db_session)
    db_session.refresh(original)
    assert original.status == "UNKNOWN"

    result = registry.get_adapter("BANK").query_status(original.reference)
    assert confirmation.apply(db_session, result) == "APPLIED"
    db_session.refresh(original)
    db_session.refresh(escrow)
    assert (original.status, escrow.state) == ("FAILED", "RELEASE_PENDING")  # direction locked

    # One same-direction linked retry (the A5 path, Phase 7, uses exactly this call).
    with transaction(db_session):
        locked = escrow_service.lock_escrow(db_session, escrow.id)
        retry = payments.reserve_release(db_session, locked, trigger="A5_RETRY",
                                         actor_type="ADMIN", actor_id=None,
                                         reason="provider confirmed it never received it",
                                         retry_of=original.id)
    payments.dispatch_after_commit(db_session, retry.id)
    assert (retry.amount_vnd, retry.counterparty_ref) == (original.amount_vnd,
                                                          original.counterparty_ref)

    # The original instruction arriving late is refused; only the retry exists.
    late = registry.get_adapter("BANK").dispatch(_original_instruction(original))
    assert late.status == "UNKNOWN" and "409" in late.detail
    refs = [i["eps_reference"] for i in _instructions(live_providers)]
    assert refs == [retry.reference]

    live_providers.post(f"/control/instructions/{_instructions(live_providers)[0]['id']}"
                        "/succeed")
    db_session.refresh(escrow)
    assert escrow.state == "RELEASED"
    assert _successes(db_session, escrow, "RELEASE") == 1
