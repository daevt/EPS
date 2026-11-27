"""T014 — cryptographic primitives."""

import pytest
from cryptography.fernet import Fernet

from app.core import security


def test_tokens_are_random_and_long():
    a, b = security.new_token(), security.new_token()
    assert a != b
    assert len(a) >= 43  # 32 bytes base64url


def test_sha256_hex_is_stable():
    assert security.sha256_hex("abc") == security.sha256_hex(b"abc")
    assert len(security.sha256_hex("abc")) == 64


def test_argon2id_hash_and_verify():
    stored = security.hash_secret("correct horse")
    assert stored.startswith("$argon2id$")
    assert security.verify_secret(stored, "correct horse")
    assert not security.verify_secret(stored, "wrong")
    assert not security.verify_secret("not-a-hash", "x")


def test_hmac_sign_and_verify_detects_tampering():
    sig = security.hmac_sign("s3cret", b"1700000000.{}")
    assert security.hmac_verify("s3cret", b"1700000000.{}", sig)
    assert not security.hmac_verify("s3cret", b"1700000000.{ }", sig)
    assert not security.hmac_verify("other", b"1700000000.{}", sig)
    assert not security.hmac_verify("s3cret", b"1700000000.{}", "")


def test_fernet_roundtrip_and_wrong_key():
    key = Fernet.generate_key().decode()
    token = security.fernet_encrypt(key, b"JBSWY3DPEHPK3PXP")
    assert security.fernet_decrypt(key, token) == b"JBSWY3DPEHPK3PXP"
    with pytest.raises(ValueError):
        security.fernet_decrypt(Fernet.generate_key().decode(), token)
