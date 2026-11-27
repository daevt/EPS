"""Cryptographic primitives shared by modules (research.md R4, R7, R9).

No business logic lives here.
"""

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, InvalidToken

# Argon2id with library defaults (OWASP-compatible parameters).
_hasher = PasswordHasher()


def new_token(nbytes: int = 32) -> str:
    """URL-safe random token with ``nbytes`` bytes of entropy."""
    return secrets.token_urlsafe(nbytes)


def sha256_hex(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def hash_secret(plain: str) -> str:
    """Argon2id hash for passwords and client secrets."""
    return _hasher.hash(plain)


def verify_secret(stored_hash: str, plain: str) -> bool:
    try:
        return _hasher.verify(stored_hash, plain)
    except (VerificationError, InvalidHashError):
        return False


def secret_needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)


def hmac_sign(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def hmac_verify(secret: str, message: bytes, signature: str) -> bool:
    expected = hmac_sign(secret, message)
    return hmac.compare_digest(expected, signature or "")


def fernet_encrypt(key: str, data: bytes) -> bytes:
    return Fernet(key.encode()).encrypt(data)


def fernet_decrypt(key: str, token: bytes) -> bytes:
    try:
        return Fernet(key.encode()).decrypt(token)
    except InvalidToken as exc:
        raise ValueError("ciphertext could not be decrypted") from exc
