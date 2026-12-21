"""T009 — settings load from the committed template and validate secrets."""

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_env_example_loads_every_variable():
    s = Settings(_env_file=".env.example")  # type: ignore[call-arg]
    assert s.APP_ENV == "local"
    assert s.EVIDENCE_MAX_FILES == 5
    assert s.evidence_max_file_bytes == 10 * 1024 * 1024
    assert s.evidence_allowed_types == [
        "application/pdf", "image/png", "image/jpeg", "text/plain"
    ]
    assert s.PROVIDER_DISPATCH_TIMEOUT_SECONDS == 5
    assert s.PROVIDER_RESULT_WAIT_SECONDS == 120
    assert s.PROVIDER_NOT_FOUND_GRACE_SECONDS == 30
    assert s.LOGIN_LOCK_THRESHOLD == 5


def test_every_template_variable_is_declared():
    declared = set(Settings.model_fields)
    with open(".env.example", encoding="utf-8") as fh:
        names = {line.split("=", 1)[0] for line in fh if "=" in line and not line.startswith("#")}
    assert names <= declared, names - declared


def test_invalid_fernet_key_fails_outside_local():
    with pytest.raises(ValidationError, match="MFA_ENCRYPTION_KEY"):
        Settings(_env_file=".env.example", APP_ENV="production")  # type: ignore[call-arg]


def test_placeholder_hmac_secret_fails_outside_local():
    from cryptography.fernet import Fernet

    with pytest.raises(ValidationError, match="HMAC_SECRET"):
        Settings(  # type: ignore[call-arg]
            _env_file=".env.example",
            APP_ENV="production",
            MFA_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        )


def test_non_positive_limits_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=".env.example", EVIDENCE_MAX_FILES=0)  # type: ignore[call-arg]
