"""Password policy and hashing (spec FR-008, research.md R7). Argon2id via core.security."""

from app.core import security
from app.core.errors import ValidationFailed

MIN_LENGTH = 8
MAX_LENGTH = 128

# Pre-computed hash used to equalize timing when the account does not exist.
_DUMMY_HASH = security.hash_secret("dummy-password-for-timing")


def validate_password(password: str) -> None:
    if len(password) < MIN_LENGTH:
        raise ValidationFailed(
            f"Password must be at least {MIN_LENGTH} characters",
            code="PASSWORD_TOO_SHORT",
            errors=[{"field": "password", "message": f"minimum {MIN_LENGTH} characters"}],
        )
    if len(password) > MAX_LENGTH:
        raise ValidationFailed(
            f"Password must be at most {MAX_LENGTH} characters",
            code="PASSWORD_TOO_LONG",
            errors=[{"field": "password", "message": f"maximum {MAX_LENGTH} characters"}],
        )


def hash_password(password: str) -> str:
    validate_password(password)
    return security.hash_secret(password)


def verify_password(stored_hash: str, password: str) -> bool:
    return security.verify_secret(stored_hash, password)


def burn_verification_time(password: str) -> None:
    """Spend the same time as a real verification (unknown account)."""
    security.verify_secret(_DUMMY_HASH, password)


def needs_rehash(stored_hash: str) -> bool:
    return security.secret_needs_rehash(stored_hash)
