"""A3 View Basic Analytics (T118; spec FR-071, A3-AC1…AC6, SC-008).

One aggregate query per request (count and VND sum per lifecycle state), filtered by escrow
CREATION time and optional transaction type. Read-only: nothing is written except the
caller's ``ADMIN_VIEWED`` audit row.

Accounting (A3-AC2): held funds = HELD + DELIVERED + RELEASE_PENDING + REFUND_PENDING, each
escrow counted exactly once (a reserved payout whose attempt FAILED is still RELEASE_PENDING
or REFUND_PENDING, so it stays in held exactly once). FUNDING_PENDING is unconfirmed money
and is reported separately, never as held.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import ValidationFailed
from app.modules.escrow import service as escrow_service
from app.modules.escrow.models import STATES

HELD_STATES = ("HELD", "DELIVERED", "RELEASE_PENDING", "REFUND_PENDING")


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def report(session: Session, *, created_from: datetime, created_to: datetime,
           transaction_type: str | None) -> dict[str, Any]:
    created_from, created_to = _aware(created_from), _aware(created_to)
    if created_from >= created_to:
        raise ValidationFailed("'from' must be earlier than 'to'", code="INVALID_INTERVAL",
                               errors=[{"field": "from", "message": "must be before 'to'"}])
    totals = escrow_service.state_totals(session, created_from=created_from,
                                         created_to=created_to,
                                         transaction_type=transaction_type)
    by_state = [{"state": s, "count": totals.get(s, (0, 0))[0],
                 "amount_vnd": totals.get(s, (0, 0))[1]} for s in STATES]

    def amount(*states: str) -> int:
        return sum(totals.get(s, (0, 0))[1] for s in states)

    return {
        "observed_at": clock.now(),
        "simulated": True,
        "filters": {"from": created_from.isoformat(), "to": created_to.isoformat(),
                    "transaction_type": transaction_type},
        "by_state": by_state,
        "held_amount_vnd": amount(*HELD_STATES),
        "pending_funding_amount_vnd": amount("FUNDING_PENDING"),
        "released_amount_vnd": amount("RELEASED"),
        "refunded_amount_vnd": amount("REFUNDED"),
    }
