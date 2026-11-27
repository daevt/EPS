"""Create the local env files for the Docker stack if they do not exist (never overwrites).

    python scripts/init_env.py

* backend/.env       from backend/.env.example, with a generated Fernet MFA key and
                     generated provider HMAC secrets;
* mock_providers.env from mock_providers.env.example, with the SAME HMAC secrets (EPS and
                     the simulated providers must share them to verify signatures).
Standard library only, so it runs before any dependency is installed.
"""

import base64
import os
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_ENV = ROOT / "backend" / ".env"
MOCK_ENV = ROOT / "mock_providers.env"


def _set(text: str, key: str, value: str) -> str:
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.M)
    if pattern.search(text):
        return pattern.sub(f"{key}={value}", text)
    return f"{text}\n{key}={value}\n"


def main() -> int:
    if BACKEND_ENV.exists() and MOCK_ENV.exists():
        print("env files already exist; nothing to do")
        return 0
    if BACKEND_ENV.exists() != MOCK_ENV.exists():
        print("error: only one of backend/.env and mock_providers.env exists; their HMAC "
              "secrets must match — create or delete both", file=sys.stderr)
        return 2
    bank, gateway = secrets.token_hex(32), secrets.token_hex(32)
    fernet_key = base64.urlsafe_b64encode(os.urandom(32)).decode()

    backend = (ROOT / "backend" / ".env.example").read_text(encoding="utf-8")
    backend = _set(backend, "MFA_ENCRYPTION_KEY", fernet_key)
    backend = _set(backend, "PROVIDER_BANK_HMAC_SECRET", bank)
    backend = _set(backend, "PROVIDER_GATEWAY_HMAC_SECRET", gateway)
    BACKEND_ENV.write_text(backend, encoding="utf-8")

    mock = (ROOT / "mock_providers.env.example").read_text(encoding="utf-8")
    mock = _set(mock, "PROVIDER_BANK_HMAC_SECRET", bank)
    mock = _set(mock, "PROVIDER_GATEWAY_HMAC_SECRET", gateway)
    MOCK_ENV.write_text(mock, encoding="utf-8")
    print("created backend/.env and mock_providers.env with generated secrets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
