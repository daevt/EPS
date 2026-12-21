"""The ONLY writer of ``Escrow.state`` (constitution II, spec §3.2 T1–T15, T048).

The transition table below is data and mirrors spec §3.2 one-to-one. Any (state, trigger)
pair that is not in the table raises ``Conflict("INVALID_STATE")`` with no change.
Business guards (who may act, blocking conditions, evidence) are checked by the calling
service under the escrow row lock *before* calling ``apply``.
"""

from typing import Any

from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict
from app.modules.audit import service as audit
from app.modules.escrow.models import TERMINAL_STATES, Escrow

TRIGGERS = (
    "B1", "S1_ACCEPT", "S1_REJECT", "B2", "B3", "P1_SUCCEEDED", "P1_FAILED", "S2", "B4",
    "U8_ACCEPT", "A1_RELEASE", "A1_REFUND", "P2_SUCCEEDED", "P3_SUCCEEDED",
)

# (from_state, trigger) -> to_state.  None = escrow being created.  Spec ids in comments.
TRANSITIONS: dict[tuple[str | None, str], str] = {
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
    ("DELIVERED", "U8_ACCEPT"): "REFUND_PENDING",           # T11
    ("HELD", "A1_RELEASE"): "RELEASE_PENDING",              # T12
    ("DELIVERED", "A1_RELEASE"): "RELEASE_PENDING",         # T12
    ("HELD", "A1_REFUND"): "REFUND_PENDING",                # T13
    ("DELIVERED", "A1_REFUND"): "REFUND_PENDING",           # T13
    ("RELEASE_PENDING", "P2_SUCCEEDED"): "RELEASED",        # T14
    ("REFUND_PENDING", "P3_SUCCEEDED"): "REFUNDED",         # T15
}

# Audit event recorded for each trigger (data-model.md §7 catalogue).
EVENTS: dict[str, str] = {
    "B1": "ESCROW_CREATED",
    "S1_ACCEPT": "TERMS_ACCEPTED",
    "S1_REJECT": "ESCROW_CANCELLED",
    "B2": "ESCROW_CANCELLED",
    "B3": "FUNDING_REQUESTED",
    "P1_SUCCEEDED": "FUNDING_CONFIRMED",
    "P1_FAILED": "FUNDING_FAILED",
    "S2": "DELIVERY_RECORDED",
    "B4": "RELEASE_REQUESTED",
    "U8_ACCEPT": "REFUND_PROPOSAL_APPROVED",
    "A1_RELEASE": "DISPUTE_RESOLVED",
    "A1_REFUND": "DISPUTE_RESOLVED",
    "P2_SUCCEEDED": "RELEASE_CONFIRMED",
    "P3_SUCCEEDED": "REFUND_CONFIRMED",
}

RESERVED_PAYOUT_STATES = ("RELEASE_PENDING", "REFUND_PENDING")


def target_state(current: str | None, trigger: str) -> str | None:
    return TRANSITIONS.get((current, trigger))


def can_apply(escrow: Escrow, trigger: str) -> bool:
    return target_state(escrow.state, trigger) is not None


def is_payout_reserved(escrow: Escrow) -> bool:
    """Spec §3.2 "Reserved payout": the only predicate guards may use for it."""
    return escrow.state in RESERVED_PAYOUT_STATES


def is_terminal(escrow: Escrow) -> bool:
    return escrow.state in TERMINAL_STATES


def apply(
    session: Session,
    escrow: Escrow,
    trigger: str,
    *,
    actor_type: str,
    actor_id: Any = None,
    reason: str | None = None,
    cancelled_by: str | None = None,
    details: dict[str, Any] | None = None,
) -> str:
    """Validate and perform one transition, then append its audit event.

    The escrow must already be added to ``session`` (and, except for B1, locked by the
    caller). Returns the new state.
    """
    previous: str | None = escrow.state
    new_state = target_state(previous, trigger)
    if new_state is None:
        raise Conflict("INVALID_STATE",
                       f"Action {trigger} is not allowed while the escrow is {previous}")
    now = clock.now()
    if new_state == "CANCELLED":
        if not reason or not reason.strip():
            raise ValueError("a cancellation reason is required")
        escrow.cancel_reason = reason.strip()
        escrow.cancelled_by = cancelled_by
    if new_state == "HELD":
        escrow.held_at = now
    if new_state == "DELIVERED":
        escrow.delivered_at = now
    if new_state in TERMINAL_STATES:
        escrow.closed_at = now
    escrow.state = new_state
    escrow.state_version = (escrow.state_version or 0) + 1
    session.flush()
    audit.record(
        session,
        actor_type=actor_type,
        actor_id=actor_id,
        event_type=EVENTS[trigger],
        escrow_id=escrow.id,
        entity_type="escrow",
        entity_id=escrow.id,
        previous_state=previous,
        new_state=new_state,
        reason=reason,
        details={"trigger": trigger, "state_version": escrow.state_version, **(details or {})},
    )
    return new_state
