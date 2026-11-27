"""Helpers for end-to-end tests: one HTTP client per person, with CSRF and fresh
Idempotency-Keys, plus access to the live simulated providers' control API."""

import uuid
from dataclasses import dataclass

from fastapi.testclient import TestClient

from tests.factories import login

API = "/api/v1"


@dataclass
class Actor:
    client: TestClient
    csrf: str

    def get(self, path: str, **kw):
        r = self.client.get(API + path, **kw)
        return r

    def post(self, path: str, *, key: str | None = None, **kw):
        headers = {"X-CSRF-Token": self.csrf, "Idempotency-Key": key or f"e2e-{uuid.uuid4()}",
                   **kw.pop("headers", {})}
        return self.client.post(API + path, headers=headers, **kw)

    def escrow(self, escrow_id) -> dict:
        r = self.get(f"/escrows/{escrow_id}")
        assert r.status_code == 200, r.text
        return r.json()


def actor(app, test_user) -> Actor:
    c = TestClient(app)
    return Actor(c, login(c, test_user))


def instruction_id(control, reference: str) -> str:
    return next(i["id"] for i in control.get("/control/instructions").json()
                if i["eps_reference"] == reference)


def provider_act(control, reference: str, action: str) -> dict:
    """Make the simulated provider do ``action`` (succeed, fail, succeed?hold=true, resend...)."""
    r = control.post(f"/control/instructions/{instruction_id(control, reference)}/{action}")
    assert r.status_code == 200, r.text
    return r.json()


def current_reference(escrow: dict) -> str:
    return escrow["payment_status"]["current_attempt"]["reference"]
