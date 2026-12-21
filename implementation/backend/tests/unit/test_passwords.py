"""T026 — password policy and Argon2id hashing (FR-008)."""

import pytest

from app.core.errors import ValidationFailed
from app.modules.auth import passwords


def test_short_password_rejected():
    with pytest.raises(ValidationFailed) as exc:
        passwords.hash_password("short7!")
    assert exc.value.code == "PASSWORD_TOO_SHORT"


def test_too_long_password_rejected():
    with pytest.raises(ValidationFailed) as exc:
        passwords.hash_password("x" * 129)
    assert exc.value.code == "PASSWORD_TOO_LONG"


def test_eight_characters_accepted_and_verified():
    stored = passwords.hash_password("12345678")
    assert stored.startswith("$argon2id$")
    assert passwords.verify_password(stored, "12345678")
    assert not passwords.verify_password(stored, "12345679")
    assert not passwords.needs_rehash(stored)


def test_burn_verification_time_does_not_raise():
    passwords.burn_verification_time("anything")
