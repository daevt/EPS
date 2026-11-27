"""T012 — problem+json rendering and status mapping."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core import errors
from app.core.request_context import RequestIdMiddleware


@pytest.fixture
def err_client() -> TestClient:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    errors.install_error_handlers(app)

    class Body(BaseModel):
        amount: int

    @app.get("/conflict")
    def conflict():
        raise errors.Conflict("INVALID_STATE", "Escrow is not in AWAITING_FUNDING")

    @app.get("/notfound")
    def notfound():
        raise errors.NotFound()

    @app.get("/locked")
    def locked():
        raise errors.Locked(code="ACCOUNT_LOCKED")

    @app.post("/validate")
    def validate(body: Body):
        return body

    @app.get("/boom")
    def boom():
        raise RuntimeError("internal secret detail")

    return TestClient(app, raise_server_exceptions=False)


def test_domain_error_is_problem_json_with_code_and_correlation(err_client):
    r = err_client.get("/conflict", headers={"X-Request-ID": "req-123"})
    assert r.status_code == 409
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["code"] == "INVALID_STATE"
    assert body["status"] == 409
    assert body["detail"] == "Escrow is not in AWAITING_FUNDING"
    assert body["correlation_id"] == "req-123"
    assert r.headers["x-request-id"] == "req-123"


@pytest.mark.parametrize(("path", "status", "code"), [
    ("/notfound", 404, "NOT_FOUND"),
    ("/locked", 423, "ACCOUNT_LOCKED"),
])
def test_status_mapping(err_client, path, status, code):
    r = err_client.get(path)
    assert (r.status_code, r.json()["code"]) == (status, code)


def test_request_validation_returns_422_with_field_errors(err_client):
    r = err_client.post("/validate", json={"amount": "lots"})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "VALIDATION_FAILED"
    assert body["errors"][0]["field"] == "amount"


def test_unknown_route_is_problem_json(err_client):
    r = err_client.get("/nope")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"


def test_unhandled_error_hides_internals(err_client):
    r = err_client.get("/boom")
    assert r.status_code == 500
    assert r.json()["code"] == "INTERNAL_ERROR"
    assert "secret" not in r.text


def test_generated_request_id_when_absent(err_client):
    r = err_client.get("/notfound")
    assert len(r.json()["correlation_id"]) == 36
    assert r.headers["x-request-id"] == r.json()["correlation_id"]
