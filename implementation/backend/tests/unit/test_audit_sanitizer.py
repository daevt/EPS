"""T016 — sanitizer redacts secret-like keys but keeps business fields."""

from app.modules.audit.sanitizer import REDACTED, sanitize


def test_redacts_secret_like_keys_recursively():
    data = {
        "password": "p",
        "new_password": "p2",
        "client_secret": "s",
        "session_token": "t",
        "totp_secret": "t2",
        "otp": "123456",
        "code": "654321",
        "signature": "abc",
        "list": [{"api_token": "z", "ok": 1}],
    }
    out = sanitize(data)
    for key in ("password", "new_password", "client_secret", "session_token", "totp_secret",
                "otp", "code", "signature"):
        assert out[key] == REDACTED
    assert out["list"] == [{"api_token": REDACTED, "ok": 1}]


def test_keeps_business_fields():
    data = {"failure_code": "INSUFFICIENT_FUNDS", "amount_vnd": 1500000, "state": "HELD"}
    assert sanitize(data) == data


def test_does_not_mutate_input():
    data = {"password": "p"}
    sanitize(data)
    assert data == {"password": "p"}
