"""T013 — health probes for EPS and the mock-providers service."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import get_session


def test_liveness(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_readiness_with_database(client):
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 200 and r.json()["database"] == "ok"


def test_readiness_returns_503_when_database_unreachable(app_instance):
    bad_engine = create_engine(
        "postgresql+psycopg://eps:eps@127.0.0.1:1/eps_test",
        connect_args={"connect_timeout": 2},
    )

    def broken_session():
        session = Session(bind=bad_engine)
        try:
            yield session
        finally:
            session.close()

    app_instance.dependency_overrides[get_session] = broken_session
    with TestClient(app_instance) as c:
        r = c.get("/api/v1/health/ready")
    assert r.status_code == 503
    assert r.json()["code"] == "DATABASE_UNAVAILABLE"


def test_mock_providers_health(mock_app):
    with TestClient(mock_app) as c:
        r = c.get("/health")
    assert r.status_code == 200 and r.json()["service"] == "mock-providers"
