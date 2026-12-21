"""T036/T039 — the operator entry point prints secrets once and fails cleanly."""

import pytest

from app.cli import main


@pytest.mark.concurrency  # real commits; schema rebuilt by committed_db
def test_cli_end_to_end(committed_db, capsys):
    assert main(["seed-admin", "--login", "ops@eps.local", "--name", "Ops"]) == 0
    out = capsys.readouterr().out
    assert "shown only once" in out and "totp_secret:" in out and "password:" in out

    assert main(["seed-admin", "--login", "ops@eps.local", "--name", "Ops"]) == 2
    assert "already exists" in capsys.readouterr().err

    assert main(["seed-merchant", "--name", "M", "--seller-login", "ops@eps.local"]) == 2
    assert "ACTIVE ordinary account" in capsys.readouterr().err

    assert main(["reset-mfa", "--login", "ops@eps.local"]) == 0
    assert "sessions_revoked: 0" in capsys.readouterr().out
