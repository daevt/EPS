"""Provider message authentication (research.md R4; spec FR-021, FR-030).

signature = hex(HMAC_SHA256(secret, timestamp + "." + raw_body)); timestamps older than
``max_age`` seconds (or too far in the future) are rejected. Freshness uses wall-clock time
because it protects the transport, not a business deadline.
"""

import json
import time
from collections.abc import Mapping
from typing import Any

from app.core.security import hmac_sign, hmac_verify

FUTURE_SKEW_SECONDS = 60


def sign(secret: str, timestamp: int, raw_body: bytes) -> str:
    return hmac_sign(secret, str(timestamp).encode() + b"." + raw_body)


def _header(headers: Mapping[str, str], name: str) -> str | None:
    for key, value in headers.items():
        if key.lower() == name.lower():
            return value
    return None


def verify(secret: str, headers: Mapping[str, str], raw_body: bytes, max_age: int,
           now: float | None = None) -> bool:
    signature = _header(headers, "X-Provider-Signature")
    ts_raw = _header(headers, "X-Provider-Timestamp")
    if not signature or not ts_raw or not ts_raw.isdigit():
        return False
    ts = int(ts_raw)
    current = now if now is not None else time.time()
    if ts < current - max_age or ts > current + FUTURE_SKEW_SECONDS:
        return False
    return hmac_verify(secret, ts_raw.encode() + b"." + raw_body, signature)


def message_id(headers: Mapping[str, str]) -> str | None:
    return _header(headers, "X-Provider-Message-Id")


def parse_json(raw_body: bytes) -> dict[str, Any] | None:
    try:
        data = json.loads(raw_body)
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None
