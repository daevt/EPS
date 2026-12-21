"""T126 — A5 Reconcile / Retry: A5-AC1…AC8, FR-027, FR-032, FR-073, FR-074, AS-20."""

import re
import threading
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.modules.audit.models import AuditLog
from app.modules.escrow import service as escrow_service
from app.modules.payments import confirmation
from app.modules.payments.models import PaymentAttempt, ReconciliationFlag
from app.modules.payments.providers.base import QueryUnavailable
from tests.factories import (
    force_state,
    login,
    make_admin,
    make_escrow,
    make_user,
    principal_for,
    record_delivery_via_service,
    result_for,
    start_funding,
)

BASE = "/api/v1/admin/payment-attempts"


@pytest.fixture
def csrf(client, db_session):
    return login(client, make_admin(db_session, permissions=("RECONCILE",)))


def _funding(db_session, provider="BANK", status="UNKNOWN"):
    buyer = make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer)
    force_state(db_session, escrow, "AWAITING_FUNDING")
    attempt = start_funding(db_session, escrow, buyer, provider)
    attempt.status = status
    db_session.flush()
    return escrow, attempt


def _payout(db_session, kind="RELEASE", funding_provider="BANK"):
    buyer, seller = make_user(db_session), make_user(db_session)
    escrow = make_escrow(db_session, buyer=buyer, seller=seller,
                         funding_provider=funding_provider)
    force_state(db_session, escrow, "HELD", funding_provider=funding_provider)
    if kind == "RELEASE":
        record_delivery_via_service(db_session, escrow, seller)
        _, attempt_id = escrow_service.confirm_release(db_session, escrow.id,
                                                       principal_for(buyer))
    else:
        from app.modules.refunds import service as refunds

        p = refunds.propose(db_session, escrow.id, principal_for(seller), "cannot deliver")
        _, attempt_id = refunds.respond(db_session, escrow.id, p.id, principal_for(buyer),
                                        "ACCEPT")
    db_session.flush()
    return escrow, db_session.get(PaymentAttempt, attempt_id)


def _query(client, csrf, attempt, key="query-0001"):
    return client.post(f"{BASE}/{attempt.id}/status-query",
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


def _retry(client, csrf, attempt, reason="Bank confirmed failure; retrying", key="retry-0001"):
    return client.post(f"{BASE}/{attempt.id}/retry", json={"reason": reason},
                       headers={"X-CSRF-Token": csrf, "Idempotency-Key": key})


def _script(fake_providers, attempt, status, **kw):
    fake_providers[attempt.provider].query_results[attempt.reference] = result_for(
        attempt, status, channel="STATUS_QUERY", **kw)


def _fail_payout(db_session, attempt):
    assert confirmation.apply(db_session, result_for(attempt, "FAILED")) == "APPLIED"
    db_session.refresh(attempt)


# ----------------------------------------------------------------------------- query

@pytest.mark.parametrize("provider", ["BANK", "GATEWAY"])
def test_query_success_applies_funding_once(client, db_session, fake_providers, csrf,
                                            provider):  # A5-AC1
    escrow, attempt = _funding(db_session, provider)
    _script(fake_providers, attempt, "SUCCEEDED")
    r = _query(client, csrf, attempt)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["outcome"], body["provider_reported_status"], body["escrow_state"]) == (
        "APPLIED", "SUCCEEDED", "HELD")
    assert body["attempt"]["status"] == "SUCCEEDED" and body["retry_allowed"] is False
    again = _query(client, csrf, attempt, key="query-0002")
    assert again.json()["outcome"] == "DUPLICATE"  # final: no provider call, no change
    event = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "RECONCILIATION_QUERIED")).first()
    assert event.actor_type == "ADMIN" and event.details["outcome"] == "APPLIED"


def test_query_replay_returns_stored_result(client, db_session, fake_providers, csrf):
    _, attempt = _funding(db_session)
    _script(fake_providers, attempt, "SUCCEEDED")
    first = _query(client, csrf, attempt)
    again = _query(client, csrf, attempt)
    assert again.headers.get("Idempotent-Replayed") == "true" and again.json() == first.json()


@pytest.mark.parametrize("answer,outcome,reported", [
    ("PENDING", "NON_FINAL", "PENDING"),
    ("UNAVAILABLE", "UNAVAILABLE", "TIMEOUT"),
    ("MISMATCH", "MISMATCH", "MISMATCH"),
])
def test_unresolved_answers_change_nothing(client, db_session, fake_providers, csrf, answer,
                                           outcome, reported):  # A5-AC2
    escrow, attempt = _payout(db_session)
    attempt.status = "UNKNOWN"
    db_session.flush()
    if answer == "PENDING":
        _script(fake_providers, attempt, "PENDING")
    elif answer == "MISMATCH":
        _script(fake_providers, attempt, "SUCCEEDED", amount_vnd=attempt.amount_vnd + 1)
    else:
        fake_providers["BANK"].query_results[attempt.reference] = QueryUnavailable("timeout")
    body = _query(client, csrf, attempt).json()
    assert (body["outcome"], body["provider_reported_status"]) == (outcome, reported)
    assert body["attempt"]["status"] == "UNKNOWN" and body["escrow_state"] == "RELEASE_PENDING"
    assert body["retry_allowed"] is False
    assert _retry(client, csrf, attempt).status_code == 409


def test_not_found_young_stays_unresolved_old_becomes_failed(client, db_session,
                                                             fake_providers, csrf):  # FR-032
    escrow, attempt = _payout(db_session)
    _script(fake_providers, attempt, "NOT_FOUND")
    young = _query(client, csrf, attempt).json()
    assert (young["outcome"], young["attempt"]["status"]) == ("NON_FINAL", "PENDING")
    attempt.created_at = clock.now() - timedelta(hours=1)
    db_session.flush()
    _script(fake_providers, attempt, "NOT_FOUND")  # each provider answer has a new message id
    old = _query(client, csrf, attempt, key="query-0002").json()
    assert (old["outcome"], old["provider_reported_status"]) == ("APPLIED", "NOT_FOUND")
    assert old["attempt"]["status"] == "FAILED" and old["escrow_state"] == "RELEASE_PENDING"
    assert old["retry_allowed"] is True


def test_funding_failure_returns_to_awaiting_funding_and_never_retries(
        client, db_session, fake_providers, csrf):  # A5-AC3
    escrow, attempt = _funding(db_session)
    _script(fake_providers, attempt, "FAILED")
    body = _query(client, csrf, attempt).json()
    assert body["escrow_state"] == "AWAITING_FUNDING" and body["retry_allowed"] is False
    r = _retry(client, csrf, attempt)
    assert r.status_code == 409 and r.json()["code"] == "RETRY_NOT_ALLOWED"
    assert len(db_session.scalars(select(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id)).all()) == 1


# ----------------------------------------------------------------------------- retry

@pytest.mark.parametrize("kind,provider", [("RELEASE", "BANK"), ("REFUND", "BANK"),
                                           ("REFUND", "GATEWAY")])
def test_retry_creates_one_linked_identical_attempt(client, db_session, fake_providers, csrf,
                                                    kind, provider):  # A5-AC4
    escrow, failed = _payout(db_session, kind, provider)
    _fail_payout(db_session, failed)
    dispatched_before = len(fake_providers[provider].dispatched)
    r = _retry(client, csrf, failed)
    assert r.status_code == 202, r.text
    retry = db_session.get(PaymentAttempt, r.json()["id"])
    assert retry.retry_of_attempt_id == failed.id and r.json()["retry_of"] == str(failed.id)
    assert (retry.kind, retry.provider, retry.amount_vnd, retry.counterparty_ref) == (
        failed.kind, failed.provider, failed.amount_vnd, failed.counterparty_ref)
    assert (retry.initiation_trigger, retry.initiated_by_type) == ("A5_RETRY", "ADMIN")
    assert retry.initiation_reason == "Bank confirmed failure; retrying"
    assert len(fake_providers[provider].dispatched) == dispatched_before + 1
    assert db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "PAYOUT_RETRY_REQUESTED")).one().reason
    assert confirmation.apply(db_session, result_for(retry, "SUCCEEDED")) == "APPLIED"
    db_session.refresh(escrow)
    assert escrow.state == ("RELEASED" if kind == "RELEASE" else "REFUNDED")


def test_unsafe_retries_rejected(client, db_session, fake_providers, csrf):  # A5-AC5
    escrow, attempt = _payout(db_session)
    assert _retry(client, csrf, attempt).status_code == 409          # PENDING
    attempt.status = "UNKNOWN"
    db_session.flush()
    assert _retry(client, csrf, attempt, key="retry-0002").status_code == 409  # UNKNOWN
    _fail_payout(db_session, attempt)
    first = _retry(client, csrf, attempt, key="retry-0003")
    assert first.status_code == 202
    replay = _retry(client, csrf, attempt, key="retry-0003")
    assert replay.headers.get("Idempotent-Replayed") == "true"
    newer = _retry(client, csrf, attempt, key="retry-0004")
    assert newer.status_code == 409 and newer.json()["code"] == "RETRY_NOT_ALLOWED"
    retry = db_session.get(PaymentAttempt, first.json()["id"])
    confirmation.apply(db_session, result_for(retry, "SUCCEEDED"))
    assert _retry(client, csrf, retry, key="retry-0005").status_code == 409  # SUCCEEDED
    assert len(db_session.scalars(select(PaymentAttempt).where(
        PaymentAttempt.escrow_id == escrow.id)).all()) == 2


@pytest.mark.parametrize("body", [{"reason": "   "}, {"reason": ""}, {},
                                  {"reason": "x", "amount_vnd": 1}])
def test_retry_reason_required(client, db_session, csrf, body):
    _, attempt = _payout(db_session)
    _fail_payout(db_session, attempt)
    r = client.post(f"{BASE}/{attempt.id}/retry", json=body,
                    headers={"X-CSRF-Token": csrf, "Idempotency-Key": "retry-0001"})
    assert r.status_code == 422


# ----------------------------------------------------------------------------- AC6–AC8

def test_no_manual_success_route_exists(app_instance):  # A5-AC6, FR-074
    forbidden = re.compile(r"succeed|success|mark|force|override|set-state|dismiss|"
                           r"direction|resolve-flag", re.I)
    offending = [(sorted(r.methods), r.path) for r in app_instance.routes
                 if hasattr(r, "methods") and forbidden.search(r.path)]
    assert offending == []
    mutating_admin = sorted(r.path for r in app_instance.routes
                            if r.path.startswith("/api/v1/admin")
                            and getattr(r, "include_in_schema", True)
                            and set(getattr(r, "methods", ())) & {"POST", "PUT", "PATCH",
                                                                  "DELETE"})
    assert mutating_admin == [
        "/api/v1/admin/disputes/{dispute_id}/decision",
        "/api/v1/admin/payment-attempts/{attempt_id}/retry",
        "/api/v1/admin/payment-attempts/{attempt_id}/status-query",
        "/api/v1/admin/policy/versions",
    ]


@pytest.mark.concurrency
def test_callback_and_query_race_apply_once(committed_db):  # A5-AC7
    with Session(committed_db) as s:
        escrow, attempt = _funding(s)
        s.commit()
        callback = result_for(attempt, "SUCCEEDED", channel="CALLBACK")
        query = result_for(attempt, "SUCCEEDED", channel="STATUS_QUERY")
        escrow_id = escrow.id
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def run(result):
        barrier.wait(5)
        with Session(committed_db) as s:
            outcomes.append(confirmation.apply(s, result))

    threads = [threading.Thread(target=run, args=(r,)) for r in (callback, query)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)
    assert sorted(outcomes) == ["APPLIED", "DUPLICATE"]
    with Session(committed_db) as s:
        assert escrow_service.get(s, escrow_id).state == "HELD"


def test_unauthorized_and_unknown(client, db_session, frozen_clock):  # A5-AC8
    import uuid

    _, attempt = _payout(db_session)
    csrf = login(client, make_admin(db_session, permissions=("DISPUTE_RESOLVE",)))
    assert _query(client, csrf, attempt).status_code == 403
    assert _retry(client, csrf, attempt).status_code == 403
    assert client.get(BASE).status_code == 403
    assert client.get("/api/v1/admin/reconciliation-flags").status_code == 403
    frozen_clock.advance(seconds=30)
    csrf = login(client, make_user(db_session))
    assert _query(client, csrf, attempt).status_code == 403
    frozen_clock.advance(seconds=30)
    csrf = login(client, make_admin(db_session, permissions=("RECONCILE",)))
    ghost = type("A", (), {"id": uuid.uuid4()})()
    assert _query(client, csrf, ghost).status_code == 404
    assert _retry(client, csrf, ghost).status_code == 404


# ----------------------------------------------------------------------------- worklist/flags

def test_worklist_defaults_and_filter(client, db_session, csrf):
    _, unknown_funding = _funding(db_session)
    _, failed_funding = _funding(db_session)
    confirmation.apply(db_session, result_for(failed_funding, "FAILED"))
    _, pending_payout = _payout(db_session)
    _, failed_payout = _payout(db_session)
    _fail_payout(db_session, failed_payout)
    ids = {a["id"] for a in client.get(BASE).json()}
    assert {str(unknown_funding.id), str(pending_payout.id), str(failed_payout.id)} <= ids
    assert str(failed_funding.id) not in ids  # Buyer re-funds; nothing for A5 to do
    only_failed = client.get(BASE, params={"status": "FAILED"}).json()
    assert {a["status"] for a in only_failed} == {"FAILED"}
    assert str(failed_funding.id) in {a["id"] for a in only_failed}
    assert client.get(BASE, params={"status": "PAID"}).status_code == 422
    viewed = db_session.scalars(select(AuditLog).where(
        AuditLog.event_type == "ADMIN_VIEWED")).all()
    assert {v.details["operation"] for v in viewed} == {"admin.payment_attempts"}


def test_flags_visible_until_matched_result_closes_them(client, db_session, fake_providers,
                                                        csrf):  # FR-073, AS-20
    _, attempt = _payout(db_session)
    _script(fake_providers, attempt, "SUCCEEDED", amount_vnd=1)
    _query(client, csrf, attempt)
    flags = client.get("/api/v1/admin/reconciliation-flags", params={"status": "OPEN"}).json()
    assert [(f["attempt_reference"], f["reason"]) for f in flags] == [
        (attempt.reference, "MISMATCH")]
    flag_id = flags[0]["id"]
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        r = client.request(method, f"/api/v1/admin/reconciliation-flags/{flag_id}",
                           headers={"X-CSRF-Token": csrf})
        assert r.status_code in (404, 405)
    _script(fake_providers, attempt, "SUCCEEDED")
    assert _query(client, csrf, attempt, key="query-0002").json()["outcome"] == "APPLIED"
    closed = client.get("/api/v1/admin/reconciliation-flags", params={"status": "CLOSED"}).json()
    assert [f["id"] for f in closed] == [flag_id]
    assert db_session.get(ReconciliationFlag, flag_id).status == "CLOSED"
