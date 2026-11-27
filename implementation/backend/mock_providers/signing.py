"""HMAC-SHA256 signing of provider messages (contracts/payment-providers.md §3).

signature = hex(HMAC_SHA256(secret, timestamp + "." + raw_body))
"""

import hashlib
import hmac
import json
import time
import uuid
from typing import Any


def body_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()


def signed_headers(secret: str, body: bytes, message_id: str | None = None,
                   timestamp: int | None = None) -> dict[str, str]:
    ts = str(timestamp if timestamp is not None else int(time.time()))
    signature = hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Provider-Message-Id": message_id or str(uuid.uuid4()),
        "X-Provider-Timestamp": ts,
        "X-Provider-Signature": signature,
    }
