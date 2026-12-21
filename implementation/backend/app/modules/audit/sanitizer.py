"""Removes secret-like values from audit details (research.md R11, spec FR-084)."""

import re
from typing import Any

REDACTED = "[REDACTED]"

# Substring matches (case-insensitive) plus a few exact keys that are too short to match
# safely as substrings (e.g. "code" would otherwise hit "failure_code").
_SUBSTRING = re.compile(r"(password|secret|token|otp|signature|authorization|cookie)", re.I)
_EXACT = {"code", "mfa_code", "pin"}


def _is_sensitive(key: str) -> bool:
    return bool(_SUBSTRING.search(key)) or key.lower() in _EXACT


def sanitize(value: Any) -> Any:
    """Return a deep copy of ``value`` with sensitive keys redacted."""
    if isinstance(value, dict):
        return {
            k: (REDACTED if isinstance(k, str) and _is_sensitive(k) else sanitize(v))
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [sanitize(v) for v in value]
    return value
