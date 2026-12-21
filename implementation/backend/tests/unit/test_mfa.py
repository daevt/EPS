"""T027 — TOTP: window, expiry, replay protection, secret encryption."""

import pyotp

from app.modules.auth import mfa


def test_secret_roundtrip_is_encrypted():
    secret = mfa.generate_secret()
    blob = mfa.encrypt_secret(secret)
    assert secret.encode() not in blob
    assert mfa.decrypt_secret(blob) == secret


def test_provisioning_uri_and_qr():
    uri = mfa.provisioning_uri(mfa.generate_secret(), "user@example.test")
    assert uri.startswith("otpauth://totp/") and "issuer=EPS" in uri
    svg = mfa.qr_svg(uri)
    assert svg.startswith("<svg")


def test_current_code_verifies(frozen_clock):
    secret = pyotp.random_base32()
    step = mfa.current_step()
    assert mfa.verify(secret, mfa.code_for_step(secret, step), None) == step


def test_adjacent_steps_accepted_within_window(frozen_clock):
    secret = pyotp.random_base32()
    step = mfa.current_step()
    assert mfa.verify(secret, mfa.code_for_step(secret, step - 1), None) == step - 1
    assert mfa.verify(secret, mfa.code_for_step(secret, step + 1), None) == step + 1


def test_expired_code_rejected(frozen_clock):
    secret = pyotp.random_base32()
    old = mfa.code_for_step(secret, mfa.current_step() - 2)
    assert mfa.verify(secret, old, None) is None


def test_replay_of_same_code_rejected(frozen_clock):
    secret = pyotp.random_base32()
    step = mfa.current_step()
    code = mfa.code_for_step(secret, step)
    used = mfa.verify(secret, code, None)
    assert mfa.verify(secret, code, used) is None
    # an earlier step is also rejected once a later one has been used
    assert mfa.verify(secret, mfa.code_for_step(secret, step - 1), used) is None


def test_malformed_codes_rejected(frozen_clock):
    secret = pyotp.random_base32()
    for bad in ("", "12345", "1234567", "abcdef", None):
        assert mfa.verify(secret, bad, None) is None  # type: ignore[arg-type]
