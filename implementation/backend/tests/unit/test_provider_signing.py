"""T068 — provider message authentication (HMAC + freshness window)."""

import time

from app.modules.payments.providers import signing
from mock_providers.signing import signed_headers


def test_mock_signature_verifies_in_eps():
    body = b'{"status":"SUCCEEDED"}'
    headers = signed_headers("s3cret", body)
    assert signing.verify("s3cret", headers, body, max_age=300)
    assert signing.message_id(headers) == headers["X-Provider-Message-Id"]


def test_tampered_body_or_wrong_secret_rejected():
    body = b'{"amount_vnd":1000}'
    headers = signed_headers("s3cret", body)
    assert not signing.verify("s3cret", headers, b'{"amount_vnd":1001}', max_age=300)
    assert not signing.verify("other", headers, body, max_age=300)


def test_stale_and_future_timestamps_rejected():
    body = b"{}"
    now = int(time.time())
    old = signed_headers("s", body, timestamp=now - 301)
    future = signed_headers("s", body, timestamp=now + 120)
    fresh = signed_headers("s", body, timestamp=now - 299)
    assert not signing.verify("s", old, body, max_age=300)
    assert not signing.verify("s", future, body, max_age=300)
    assert signing.verify("s", fresh, body, max_age=300)


def test_missing_headers_rejected():
    assert not signing.verify("s", {}, b"{}", max_age=300)
    assert not signing.verify("s", {"X-Provider-Signature": "x",
                                    "X-Provider-Timestamp": "abc"}, b"{}", max_age=300)


def test_headers_are_case_insensitive():
    body = b"{}"
    headers = {k.lower(): v for k, v in signed_headers("s", body).items()}
    assert signing.verify("s", headers, body, max_age=300)


def test_parse_json():
    assert signing.parse_json(b'{"a":1}') == {"a": 1}
    assert signing.parse_json(b"[1]") is None
    assert signing.parse_json(b"\xff") is None
