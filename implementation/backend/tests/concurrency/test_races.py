"""T154 — real-commit race suite (SC-003; B2-AC4, B3-AC5, B4-AC6, U5-AC5, U8-AC5, P1-AC9,
A5-AC7). Each scenario runs ``EPS_RACE_ITERATIONS`` times (default 100) with real threads,
a ``threading.Barrier`` and separate database sessions against committed data.

After every run the money invariants are checked:
* at most one active (PENDING/UNKNOWN) attempt, one successful funding, one successful payout;
* the escrow state is consistent with its attempts;
* exactly one ``entity_type='escrow'`` audit row per committed transition (state_version);
* losers got a conflict (or a replay), never a second success.
"""

import os
import threading
import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import DomainError
from app.core.idempotency import IdempotencyContext, run_idempotent
from app.modules.admin import reconciliation_service as reconciliation
from app.modules.audit.models import AuditLog
from app.modules.disputes import service as disputes
from app.modules.escrow import service as escrow_service
from app.modules.escrow.models import Escrow
from app.modules.payments import confirmation, sweeper
from app.modules.payments import service as payments
from app.modules.payments.models import PaymentAttempt
from app.modules.policy import service as policy
from app.modules.refunds import service as refunds
from tests.factories import (
    admin_principal,
    force_state,
    make_admin,
    make_escrow,
    make_user,
    open_dispute_via_service,
    principal_for,
    record_delivery_via_service,
    result_for,
    start_funding,
)

pytestmark = pytest.mark.concurrency
ITERATIONS = int(os.environ.get("EPS_RACE_ITERATIONS", "100"))
OK = "OK"


# ----------------------------------------------------------------------------- harness

def race(engine, *fns: Callable[[Session], object]) -> list[str]:
    """Run ``fns`` concurrently, each in its own session/transaction; return outcomes."""
    barrier = threading.Barrier(len(fns))
    outcomes: list[str | None] = [None] * len(fns)

    def run(i, fn):
        with Session(engine, expire_on_commit=False) as s:
            barrier.wait(10)
            try:
                result = fn(s)
                s.commit()
                outcomes[i] = result if isinstance(result, str) else OK
            except DomainError as exc:
                s.rollback()
                outcomes[i] = exc.code
            except IntegrityError as exc:
                s.rollback()
                outcomes[i] = f"INTEGRITY:{exc.orig.diag.constraint_name}"

    threads = [threading.Thread(target=run, args=(i, fn)) for i, fn in enumerate(fns)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert all(o is not None for o in outcomes), f"a racer did not finish: {outcomes}"
    return outcomes  # type: ignore[return-value]


def snapshot(engine, escrow_id) -> tuple[int, int]:
    with Session(engine) as s:
        version = s.scalar(select(Escrow.state_version).where(Escrow.id == escrow_id))
        audits = s.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.entity_type == "escrow", AuditLog.escrow_id == escrow_id))
    return version or 0, audits


def check_invariants(engine, escrow_id, before: tuple[int, int]) -> str:
    with Session(engine) as s:
        escrow = s.get(Escrow, escrow_id)
        attempts = list(s.scalars(select(PaymentAttempt).where(
            PaymentAttempt.escrow_id == escrow_id)))
        active = [a for a in attempts if a.status in ("PENDING", "UNKNOWN")]
        funded = [a for a in attempts if a.kind == "FUNDING" and a.status == "SUCCEEDED"]
        paid_out = [a for a in attempts if a.kind != "FUNDING" and a.status == "SUCCEEDED"]
        assert len(active) <= 1 and len(funded) <= 1 and len(paid_out) <= 1, attempts
        if paid_out:
            expected = "RELEASED" if paid_out[0].kind == "RELEASE" else "REFUNDED"
            assert escrow.state == expected
        if escrow.state in ("RELEASE_PENDING", "REFUND_PENDING"):
            kind = "RELEASE" if escrow.state == "RELEASE_PENDING" else "REFUND"
            payout_kinds = {a.kind for a in attempts if a.kind != "FUNDING"}
            assert payout_kinds == {kind}, "payout direction must be locked"
        if escrow.state == "FUNDING_PENDING":
            assert any(a.kind == "FUNDING" and a.status in ("PENDING", "UNKNOWN")
                       for a in attempts)
        version, audits = escrow.state_version, s.scalar(
            select(func.count()).select_from(AuditLog).where(
                AuditLog.entity_type == "escrow", AuditLog.escrow_id == escrow_id))
        assert version - before[0] == audits - before[1], "one audit row per transition"
        return escrow.state


def exactly_one_ok(outcomes: list[str], allowed_losers: set[str]) -> None:
    assert outcomes.count(OK) == 1, outcomes
    losers = [o for o in outcomes if o != OK]
    assert all(o in allowed_losers for o in losers), outcomes


@pytest.fixture
def people(committed_db):
    with Session(committed_db, expire_on_commit=False) as s:
        buyer, seller = make_user(s), make_user(s)
        admin = make_admin(s)
        s.commit()
        return {"buyer": buyer, "seller": seller, "bp": principal_for(buyer),
                "sp": principal_for(seller), "ap": admin_principal(
                    admin, ("DISPUTE_RESOLVE", "RECONCILE", "POLICY_MANAGE"))}


def setup(engine, people, state, prepare: Callable[[Session, Escrow], object] | None = None):
    with Session(engine, expire_on_commit=False) as s:
        escrow = make_escrow(s, buyer=people["buyer"], seller=people["seller"])
        if state != "AWAITING_SELLER":
            force_state(s, escrow, state)
        extra = prepare(s, escrow) if prepare else None
        s.commit()
        return escrow.id, extra


# ----------------------------------------------------------------------------- scenarios

def test_b3_vs_b3_double_funding(committed_db, people):  # B3-AC5
    for _ in range(ITERATIONS):
        eid, _ = setup(committed_db, people, "AWAITING_FUNDING")
        before = snapshot(committed_db, eid)
        out = race(committed_db,
                   lambda s: escrow_service.fund(s, eid, people["bp"], "BANK", True),
                   lambda s: escrow_service.fund(s, eid, people["bp"], "GATEWAY", True))
        exactly_one_ok(out, {"ATTEMPT_ACTIVE", "INVALID_STATE",
                             "INTEGRITY:uq_attempt_active_per_escrow"})
        assert check_invariants(committed_db, eid, before) == "FUNDING_PENDING"


def test_b2_vs_b3_cancel_or_fund(committed_db, people):  # B2-AC4
    for _ in range(ITERATIONS):
        eid, _ = setup(committed_db, people, "AWAITING_FUNDING")
        before = snapshot(committed_db, eid)
        out = race(committed_db,
                   lambda s: escrow_service.cancel(s, eid, people["bp"], "changed my mind"),
                   lambda s: escrow_service.fund(s, eid, people["bp"], "BANK", True))
        exactly_one_ok(out, {"INVALID_STATE", "FUNDING_UNRESOLVED", "ATTEMPT_ACTIVE"})
        assert check_invariants(committed_db, eid, before) in ("CANCELLED", "FUNDING_PENDING")


def _delivered_with_proposal(people):
    def prepare(s, escrow):
        record_delivery_via_service(s, escrow, people["seller"])
        return refunds.propose(s, escrow.id, people["sp"], "cannot finish").id
    return prepare


def test_b4_vs_u8_accept_vs_u5(committed_db, people):  # B4-AC6, U5-AC5, U8-AC5
    for _ in range(ITERATIONS):
        eid, pid = setup(committed_db, people, "HELD", _delivered_with_proposal(people))
        before = snapshot(committed_db, eid)
        out = race(committed_db,
                   lambda s: escrow_service.confirm_release(s, eid, people["bp"]),
                   lambda s: refunds.respond(s, eid, pid, people["bp"], "ACCEPT"),
                   lambda s: disputes.open_dispute(s, eid, people["bp"], "race", None, []))
        assert out[0] != OK  # a pending proposal or a dispute always blocks the release
        exactly_one_ok(out[1:], {"PAYOUT_RESERVED", "PROPOSAL_NOT_PENDING", "BLOCKED_BY_DISPUTE",
                                 "DISPUTE_EXISTS"})
        assert check_invariants(committed_db, eid, before) in ("REFUND_PENDING", "DELIVERED")


def test_u5_vs_u8_accept(committed_db, people):  # U5-AC5, U8-AC5
    for _ in range(ITERATIONS):
        eid, pid = setup(committed_db, people, "HELD", _delivered_with_proposal(people))
        before = snapshot(committed_db, eid)
        out = race(committed_db,
                   lambda s: refunds.respond(s, eid, pid, people["bp"], "ACCEPT"),
                   lambda s: disputes.open_dispute(s, eid, people["sp"], "race", None, []))
        exactly_one_ok(out, {"PAYOUT_RESERVED", "PROPOSAL_NOT_PENDING", "BLOCKED_BY_DISPUTE"})
        state = check_invariants(committed_db, eid, before)
        assert state == ("REFUND_PENDING" if out[0] == OK else "DELIVERED")


def test_u6_vs_a1(committed_db, people):  # U6-AC2, A1-AC2
    for _ in range(ITERATIONS):
        eid, did = setup(committed_db, people, "HELD",
                         lambda s, e: open_dispute_via_service(s, e, people["buyer"]).id)
        before = snapshot(committed_db, eid)
        out = race(committed_db,
                   lambda s: disputes.add_evidence(s, did, people["sp"], "late proof", []),
                   lambda s: disputes.decide(s, people["ap"], did, "REFUND", "decided", 0))
        exactly_one_ok(out, {"DISPUTE_CLOSED", "STALE_EVIDENCE_REVISION"})
        state = check_invariants(committed_db, eid, before)
        assert state == ("REFUND_PENDING" if out[1] == OK else "HELD")


def _funding_pending(people):
    def prepare(s, escrow):
        force_state(s, escrow, "AWAITING_FUNDING")
        return start_funding(s, escrow, people["buyer"])
    return prepare


@pytest.mark.parametrize("variant", ["same_message_id", "new_message_id", "callback_vs_query"])
def test_two_results_apply_once(committed_db, people, variant):  # P1-AC9, A5-AC7
    for _ in range(ITERATIONS):
        eid, attempt = setup(committed_db, people, "AWAITING_SELLER", _funding_pending(people))
        before = snapshot(committed_db, eid)
        mid = str(uuid.uuid4())
        first = result_for(attempt, "SUCCEEDED", message_id=mid)
        second = {
            "same_message_id": result_for(attempt, "SUCCEEDED", message_id=mid),
            "new_message_id": result_for(attempt, "SUCCEEDED"),
            "callback_vs_query": result_for(attempt, "SUCCEEDED", channel="STATUS_QUERY"),
        }[variant]
        out = race(committed_db, lambda s: confirmation.apply(s, first),
                   lambda s: confirmation.apply(s, second))
        assert sorted(out) == ["APPLIED", "DUPLICATE"], out
        assert check_invariants(committed_db, eid, before) == "HELD"


def _failed_release(people):
    def prepare(s, escrow):
        record_delivery_via_service(s, escrow, people["seller"])
        _, attempt_id = escrow_service.confirm_release(s, escrow.id, people["bp"])
        s.commit()
        confirmation.apply(s, result_for(s.get(PaymentAttempt, attempt_id), "FAILED"))
        return attempt_id
    return prepare


def test_a5_retry_vs_retry(committed_db, people):  # A5-AC5
    for _ in range(ITERATIONS):
        eid, aid = setup(committed_db, people, "HELD", _failed_release(people))
        before = snapshot(committed_db, eid)
        out = race(committed_db,
                   lambda s: reconciliation.retry_payout(s, people["ap"], aid, "retry A"),
                   lambda s: reconciliation.retry_payout(s, people["ap"], aid, "retry B"))
        exactly_one_ok(out, {"RETRY_NOT_ALLOWED", "ATTEMPT_ACTIVE",
                             "INTEGRITY:uq_attempt_active_per_escrow"})
        assert check_invariants(committed_db, eid, before) == "RELEASE_PENDING"
        with Session(committed_db) as s:
            assert s.scalar(select(func.count()).select_from(PaymentAttempt).where(
                PaymentAttempt.retry_of_attempt_id == aid)) == 1


def test_a2_vs_a2_policy(committed_db, people):  # A2-AC3
    for i in range(ITERATIONS):
        with Session(committed_db) as s:
            base = policy.current(s).version
        out = race(committed_db,
                   lambda s: policy.publish(s, admin_id=people["ap"].user_id, base_version=base,
                                            goods=i % 2 == 0, services=True, reason="a"),
                   lambda s: policy.publish(s, admin_id=people["ap"].user_id, base_version=base,
                                            goods=i % 2 == 0, services=False, reason="b"))
        exactly_one_ok(out, {"STALE_POLICY_VERSION", "INTEGRITY:uq_policy_versions_version"})
        with Session(committed_db) as s:
            assert policy.current(s).version == base + 1


def test_b1_same_key_creates_one_escrow(committed_db, people):  # FR-028
    seller_login = people["seller"].login
    for _ in range(ITERATIONS):
        key = f"race-{uuid.uuid4()}"
        payload = {"seller": seller_login, "amount": 1000}
        replayed: list[bool] = []

        def create(s):
            ctx = IdempotencyContext.build("USER", people["bp"].user_id, "escrow.create", key,
                                           payload)

            def operation():
                e = escrow_service.create_escrow(
                    s, buyer_id=people["bp"].user_id, seller_login=seller_login,
                    transaction_type="GOODS", amount_vnd=1000,
                    deliverable_description=key, acceptance_criteria="y")
                return 201, {"id": str(e.id)}, e.id

            result = run_idempotent(s, ctx, operation)
            replayed.append(result.replayed)
            return OK

        out = race(committed_db, create, create)
        assert out == [OK, OK] and sorted(replayed) == [False, True]
        with Session(committed_db) as s:
            from app.modules.escrow.models import EscrowTerms

            assert s.scalar(select(func.count()).select_from(EscrowTerms).where(
                EscrowTerms.deliverable_description == key)) == 1


def test_sweeper_vs_callback(committed_db, people):  # FR-026: never FAILED, applied once
    for _ in range(ITERATIONS):
        eid, attempt = setup(committed_db, people, "AWAITING_SELLER", _funding_pending(people))
        with Session(committed_db) as s:
            s.execute(update(PaymentAttempt).where(PaymentAttempt.id == attempt.id)
                      .values(created_at=clock.now() - timedelta(hours=1)))
            s.commit()
        before = snapshot(committed_db, eid)
        out = race(committed_db, lambda s: str(sweeper.run_once(s) >= 0),
                   lambda s: confirmation.apply(s, result_for(attempt, "SUCCEEDED")))
        assert out[1] == "APPLIED", out
        with Session(committed_db) as s:
            assert s.get(PaymentAttempt, attempt.id).status == "SUCCEEDED"
        assert check_invariants(committed_db, eid, before) == "HELD"


def test_not_found_query_vs_late_dispatch(committed_db, people):  # FR-032
    def prepare(s, escrow):
        record_delivery_via_service(s, escrow, people["seller"])
        _, attempt_id = escrow_service.confirm_release(s, escrow.id, people["bp"])
        s.flush()
        a = s.get(PaymentAttempt, attempt_id)
        a.created_at = clock.now() - timedelta(hours=1)
        return a

    for _ in range(ITERATIONS):
        eid, attempt = setup(committed_db, people, "HELD", prepare)
        before = snapshot(committed_db, eid)
        not_found = result_for(attempt, "NOT_FOUND", channel="STATUS_QUERY", provider_ref=None)
        out = race(committed_db, lambda s: confirmation.apply(s, not_found),
                   lambda s: payments.dispatch_after_commit(s, attempt.id) and OK)
        assert out[0] == "APPLIED", out
        with Session(committed_db) as s:
            assert s.get(PaymentAttempt, attempt.id).status == "FAILED"
        assert check_invariants(committed_db, eid, before) == "RELEASE_PENDING"
