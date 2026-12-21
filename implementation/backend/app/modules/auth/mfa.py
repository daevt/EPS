"""TOTP MFA (RFC 6238; spec FR-002, research.md R7).

30-second steps, 6 digits, ±1 step window. A code is accepted only for a step later than
``last_used_step``, which rejects replays. Secrets are stored Fernet-encrypted.
"""

import hmac
from datetime import datetime

import pyotp
import segno

from app.config import get_settings
from app.core import clock, security

STEP_SECONDS = 30
DIGITS = 6
WINDOW = 1
ISSUER = "EPS (simulated)"


def generate_secret() -> str:
    return pyotp.random_base32()


def encrypt_secret(secret: str) -> bytes:
    return security.fernet_encrypt(get_settings().MFA_ENCRYPTION_KEY, secret.encode())


def decrypt_secret(blob: bytes) -> str:
    return security.fernet_decrypt(get_settings().MFA_ENCRYPTION_KEY, blob).decode()


def provisioning_uri(secret: str, login_identifier: str) -> str:
    return pyotp.TOTP(secret, digits=DIGITS, interval=STEP_SECONDS).provisioning_uri(
        name=login_identifier, issuer_name=ISSUER
    )


def qr_svg(uri: str) -> str:
    return segno.make(uri, error="m").svg_inline(scale=4)


def current_step(at: datetime | None = None) -> int:
    moment = at or clock.now()
    return int(moment.timestamp()) // STEP_SECONDS


def code_for_step(secret: str, step: int) -> str:
    return pyotp.TOTP(secret, digits=DIGITS, interval=STEP_SECONDS).at(step * STEP_SECONDS)


def verify(secret: str, code: str, last_used_step: int | None) -> int | None:
    """Return the matched step, or ``None`` if the code is invalid, expired or replayed."""
    if not (isinstance(code, str) and len(code) == DIGITS and code.isdigit()):
        return None
    now_step = current_step()
    for step in range(now_step - WINDOW, now_step + WINDOW + 1):
        if last_used_step is not None and step <= last_used_step:
            continue
        if hmac.compare_digest(code_for_step(secret, step), code):
            return step
    return None
