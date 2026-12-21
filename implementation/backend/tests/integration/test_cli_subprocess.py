"""Regression: the operator CLI must work as a FRESH process (``python -m app.cli``).

In-process tests import every model through the test setup, which once hid a real bug: the
CLI did not register the escrow models, so writing any audit row (FK -> escrows) failed in
deployment. This test runs the CLI exactly as an operator would.
"""

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def _cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603 - fixed argv, test-only
        [sys.executable, "-m", "app.cli", *args], cwd=BACKEND, env=dict(os.environ),
        capture_output=True, text=True, timeout=120)


def test_cli_commands_run_in_a_fresh_process(committed_db):
    admin = _cli("seed-admin", "--login", "fresh-proc@eps.local", "--name", "Fresh")
    assert admin.returncode == 0, admin.stderr
    assert "totp_secret:" in admin.stdout
    merchants = _cli("list-merchants")
    assert merchants.returncode == 0, merchants.stderr
    missing = _cli("disable-merchant", "--client-id", "mc_missing")
    assert missing.returncode == 2 and "no Merchant client" in missing.stderr
