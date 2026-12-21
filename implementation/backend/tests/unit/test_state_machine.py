"""T049 — exhaustive transition table check against spec §3.2 (SC-002).

The expected table is copied independently from spec §3.2 T1–T15; every (state, trigger)
pair is exercised: allowed pairs reach the spec target, all others raise INVALID_STATE.
"""

import uuid
from types import SimpleNamespace

import pytest

from app.core.errors import Conflict
from app.modules.escrow import state_machine
from app.modules.escrow.models import STATES, TERMINAL_STATES

SPEC_TABLE = {
    (None, "B1"): "AWAITING_SELLER",                        # T1
    ("AWAITING_SELLER", "S1_ACCEPT"): "AWAITING_FUNDING",   # T2
    ("AWAITING_SELLER", "S1_REJECT"): "CANCELLED",          # T3
    ("AWAITING_SELLER", "B2"): "CANCELLED",                 # T4
    ("AWAITING_FUNDING", "B2"): "CANCELLED",                # T5
    ("AWAITING_FUNDING", "B3"): "FUNDING_PENDING",          # T6
    ("FUNDING_PENDING", "P1_SUCCEEDED"): "HELD",            # T7
    ("FUNDING_PENDING", "P1_FAILED"): "AWAITING_FUNDING",   # T8
    ("HELD", "S2"): "DELIVERED",                            # T9
    ("DELIVERED", "B4"): "RELEASE_PENDING",                 # T10
    ("HELD", "U8_ACCEPT"): "REFUND_PENDING",                # T11
    ("DELIVERED", "U8_ACCEPT"): "REFUND_PENDING",
    ("HELD", "A1_RELEASE"): "RELEASE_PENDING",              # T12
    ("DELIVERED", "A1_RELEASE"): "RELEASE_PENDING",
    ("HELD", "A1_REFUND"): "REFUND_PENDING",                # T13
    ("DELIVERED", "A1_REFUND"): "REFUND_PENDING",
    ("RELEASE_PENDING", "P2_SUCCEEDED"): "RELEASED",        # T14
    ("REFUND_PENDING", "P3_SUCCEEDED"): "REFUNDED",         # T15
}


class _FakeSession:
    def flush(self):
        pass


@pytest.fixture(autouse=True)
def _no_audit(monkeypatch):
    recorded = []
    monkeypatch.setattr(state_machine.audit, "record", lambda s, **kw: recorded.append(kw))
    return recorded


def _escrow(state):
    return SimpleNamespace(id=uuid.uuid4(), state=state, state_version=0, cancel_reason=None,
                           cancelled_by=None, held_at=None, delivered_at=None, closed_at=None)


def test_table_matches_spec_exactly():
    assert state_machine.TRANSITIONS == SPEC_TABLE
    assert set(state_machine.TRIGGERS) == {t for _, t in SPEC_TABLE}
    assert len(state_machine.TRIGGERS) == 14


@pytest.mark.parametrize("trigger", state_machine.TRIGGERS)
@pytest.mark.parametrize("state", STATES)
def test_every_state_trigger_pair(state, trigger, _no_audit):
    escrow = _escrow(state)
    expected = SPEC_TABLE.get((state, trigger))
    if expected is None:
        with pytest.raises(Conflict) as exc:
            state_machine.apply(_FakeSession(), escrow, trigger, actor_type="SYSTEM",
                                reason="r")
        assert exc.value.code == "INVALID_STATE"
        assert escrow.state == state and escrow.state_version == 0
        assert _no_audit == []
    else:
        new = state_machine.apply(_FakeSession(), escrow, trigger, actor_type="SYSTEM",
                                  reason="r")
        assert new == expected == escrow.state
        assert escrow.state_version == 1
        audit_kw = _no_audit[0]
        assert (audit_kw["previous_state"], audit_kw["new_state"]) == (state, expected)
        assert audit_kw["event_type"] == state_machine.EVENTS[trigger]


@pytest.mark.parametrize("state", TERMINAL_STATES)
def test_terminal_states_reject_everything(state):
    for trigger in state_machine.TRIGGERS:
        assert not state_machine.can_apply(_escrow(state), trigger)


def test_creation_only_via_b1():
    for trigger in state_machine.TRIGGERS:
        assert (state_machine.target_state(None, trigger) is not None) == (trigger == "B1")


def test_side_effects_timestamps_and_cancellation(frozen_clock):
    held = _escrow("FUNDING_PENDING")
    state_machine.apply(_FakeSession(), held, "P1_SUCCEEDED", actor_type="PROVIDER")
    assert held.held_at == frozen_clock.current and held.closed_at is None

    cancelled = _escrow("AWAITING_FUNDING")
    state_machine.apply(_FakeSession(), cancelled, "B2", actor_type="USER",
                        reason="  changed my mind ", cancelled_by="BUYER")
    assert (cancelled.cancel_reason, cancelled.cancelled_by) == ("changed my mind", "BUYER")
    assert cancelled.closed_at == frozen_clock.current


def test_cancellation_requires_reason():
    with pytest.raises(ValueError):
        state_machine.apply(_FakeSession(), _escrow("AWAITING_SELLER"), "S1_REJECT",
                            actor_type="USER", reason=" ")


@pytest.mark.parametrize("state,reserved", [(s, s in ("RELEASE_PENDING", "REFUND_PENDING"))
                                             for s in STATES])
def test_is_payout_reserved(state, reserved):
    assert state_machine.is_payout_reserved(_escrow(state)) is reserved
