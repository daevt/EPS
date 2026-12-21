"""T066 — the simulated providers behave exactly as contracts/payment-providers.md §3."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from mock_providers.signing import signed_headers


@pytest.fixture
def mock(mock_app):
    with TestClient(mock_app) as c:
        yield c


def _instruct(mock, provider="bank", ref="PAY-TEST-0001", kind="FUNDING", amount=1000,
              counterparty="SIM-BANK-000000000001"):
    return mock.post(f"/{provider}/instructions", json={
        "eps_reference": ref, "kind": kind, "amount_vnd": amount, "currency": "VND",
        "counterparty_ref": counterparty, "callback_url": "http://eps/cb/" + provider})


def _instruction_id(mock, ref):
    return next(i["id"] for i in mock.get("/control/instructions").json()
                if i["eps_reference"] == ref)


def _verify(mock_app, call):
    secret = mock_app.state.settings.PROVIDER_BANK_HMAC_SECRET
    expected = signed_headers(secret, call["body"], call["headers"]["X-Provider-Message-Id"],
                              int(call["headers"]["X-Provider-Timestamp"]))
    return expected["X-Provider-Signature"] == call["headers"]["X-Provider-Signature"]


def test_dispatch_is_idempotent_on_reference(mock):
    first = _instruct(mock)
    again = _instruct(mock)
    assert first.status_code == again.status_code == 202
    assert first.json()["provider_ref"] == again.json()["provider_ref"]
    assert len(mock.get("/control/instructions").json()) == 1


def test_gateway_rejects_release(mock):
    r = _instruct(mock, provider="gateway", kind="RELEASE")
    assert r.status_code == 422


def test_status_query_is_signed(mock, mock_app):
    _instruct(mock)
    r = mock.get("/bank/instructions/PAY-TEST-0001")
    assert r.status_code == 200 and r.json()["status"] == "PENDING"
    secret = mock_app.state.settings.PROVIDER_BANK_HMAC_SECRET
    expected = signed_headers(secret, r.content, r.headers["x-provider-message-id"],
                              int(r.headers["x-provider-timestamp"]))
    assert r.headers["x-provider-signature"] == expected["X-Provider-Signature"]


def test_not_found_voids_reference_forever(mock):
    r = mock.get("/bank/instructions/PAY-NEVER-SENT")
    assert r.status_code == 404 and r.json()["status"] == "NOT_FOUND"
    late = _instruct(mock, ref="PAY-NEVER-SENT")
    assert late.status_code == 409 and late.json()["code"] == "REFERENCE_VOIDED"
    assert mock.get("/control/instructions").json() == []


def test_succeed_sends_signed_callback_with_bank_source(mock, mock_app):
    _instruct(mock)
    iid = _instruction_id(mock, "PAY-TEST-0001")
    out = mock.post(f"/control/instructions/{iid}/succeed").json()
    assert out["instruction"]["status"] == "SUCCEEDED" and out["callback"]["status_code"] == 200
    call = mock_app.state.recorder.calls[-1]
    payload = json.loads(call["body"])
    assert payload["status"] == "SUCCEEDED" and payload["source_ref"] == "SIM-BANK-000000000001"
    assert call["url"] == "http://eps/cb/bank" and _verify(mock_app, call)


def test_gateway_funding_source_is_stable_token(mock, mock_app):
    _instruct(mock, provider="gateway", counterparty=None)
    iid = _instruction_id(mock, "PAY-TEST-0001")
    mock.post(f"/control/instructions/{iid}/succeed")
    source = json.loads(mock_app.state.recorder.calls[-1]["body"])["source_ref"]
    assert source.startswith("SIM-GW-TOK-") and len(source) == len("SIM-GW-TOK-") + 16
    assert json.loads(mock.get("/gateway/instructions/PAY-TEST-0001").content)[
        "source_ref"] == source


def test_fail_hold_deliver_resend_and_variants(mock, mock_app):
    rec = mock_app.state.recorder
    _instruct(mock)
    iid = _instruction_id(mock, "PAY-TEST-0001")
    held = mock.post(f"/control/instructions/{iid}/fail?hold=true").json()
    assert held["held"] is True and rec.calls == []
    mock.post(f"/control/instructions/{iid}/deliver-held")
    first = rec.calls[-1]
    assert json.loads(first["body"])["status"] == "FAILED"
    mock.post(f"/control/instructions/{iid}/resend")
    assert rec.calls[-1]["headers"]["X-Provider-Message-Id"] == \
        first["headers"]["X-Provider-Message-Id"]
    mock.post(f"/control/instructions/{iid}/resend-new-id")
    assert rec.calls[-1]["headers"]["X-Provider-Message-Id"] != \
        first["headers"]["X-Provider-Message-Id"]
    mock.post(f"/control/instructions/{iid}/send-contradiction")
    assert json.loads(rec.calls[-1]["body"])["status"] == "SUCCEEDED"
    assert mock.post(f"/control/instructions/{iid}/succeed").status_code == 409


def test_mismatch_pending_and_wrong_signature(mock, mock_app):
    rec = mock_app.state.recorder
    _instruct(mock, amount=5000)
    iid = _instruction_id(mock, "PAY-TEST-0001")
    mock.post(f"/control/instructions/{iid}/keep-pending")
    assert json.loads(rec.calls[-1]["body"])["status"] == "PENDING"
    mock.post(f"/control/instructions/{iid}/send-mismatch")
    assert json.loads(rec.calls[-1]["body"])["amount_vnd"] == 5001
    mock.post(f"/control/instructions/{iid}/send-wrong-signature")
    assert not _verify(mock_app, rec.calls[-1])
    # the instruction itself is still pending
    assert mock.get("/bank/instructions/PAY-TEST-0001").json()["status"] == "PENDING"


def test_timeout_mode_records_then_delays(mock):
    mock.put("/control/providers/bank/dispatch-mode", json={"mode": "TIMEOUT"})
    start = time.monotonic()
    r = _instruct(mock)
    assert r.status_code == 202 and time.monotonic() - start >= 0.3
    assert len(mock.get("/control/instructions").json()) == 1  # recorded despite the delay
    mock.put("/control/providers/bank/dispatch-mode", json={"mode": "NORMAL"})


def test_providers_report_dispatch_mode(mock):
    assert mock.get("/control/providers").json() == [
        {"provider": "BANK", "dispatch_mode": "NORMAL"},
        {"provider": "GATEWAY", "dispatch_mode": "NORMAL"}]
    mock.put("/control/providers/gateway/dispatch-mode", json={"mode": "TIMEOUT"})
    assert mock.get("/control/providers").json()[1] == {"provider": "GATEWAY",
                                                        "dispatch_mode": "TIMEOUT"}
