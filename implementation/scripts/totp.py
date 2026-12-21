"""Print the current 6-digit authenticator code for a TOTP secret (RFC 6238, SHA-1, 30 s).

    python scripts/totp.py JBSWY3DPEHPK3PXP            # current code
    python scripts/totp.py JBSWY3DPEHPK3PXP --next     # next step's code (avoids replay)
    python scripts/totp.py 'otpauth://totp/...?secret=...'

Demo/test helper only (stands in for an authenticator app). Standard library only.
"""

import base64
import hashlib
import hmac
import struct
import sys
import time
from urllib.parse import parse_qs, urlparse

STEP, DIGITS = 30, 6


def code(secret: str, step: int) -> str:
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**DIGITS).zfill(DIGITS)


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    secret = argv[0]
    if secret.startswith("otpauth://"):
        secret = parse_qs(urlparse(secret).query)["secret"][0]
    step = int(time.time()) // STEP + (1 if "--next" in argv else 0)
    print(code(secret, step))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
