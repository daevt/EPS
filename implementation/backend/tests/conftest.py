"""Shared test fixtures (T019).

* Tests run only against the ``eps_test`` database (guarded below).
* ``db_session``: per-test outer transaction + SAVEPOINT; application commits only release
  the savepoint, and everything is rolled back after the test.
* ``committed_db``: real commits for concurrency/locking tests; the schema is rebuilt
  afterwards (audit_logs is append-only even for tests, so truncation is impossible).
* ``frozen_clock``: deterministic, advanceable time.

Entity factories and login helpers are added to ``tests/factories.py`` together with the
models they create (T024 onward).
"""

import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
os.chdir(BACKEND_DIR)  # .env and alembic.ini are resolved relative to backend/

from app.config import Settings, get_settings  # noqa: E402

_base = Settings()  # type: ignore[call-arg]
TEST_DATABASE_URL = _base.TEST_DATABASE_URL or ""
if "eps_test" not in TEST_DATABASE_URL:
    raise RuntimeError("TEST_DATABASE_URL must point at the eps_test database")
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
import tempfile  # noqa: E402

os.environ["EVIDENCE_STORAGE_DIR"] = tempfile.mkdtemp(prefix="eps-evidence-")
os.environ["RESULT_SWEEPER_ENABLED"] = "false"  # tests call sweeper.run_once explicitly
os.environ["EPS_CALLBACK_BASE_URL"] = "http://testserver/api/v1/provider-callbacks"
MOCK_TEST_DATABASE_URL = _base.MOCK_TEST_DATABASE_URL or ""
if "eps_mock_test" not in MOCK_TEST_DATABASE_URL:
    raise RuntimeError("MOCK_TEST_DATABASE_URL must point at the eps_mock_test database")
get_settings.cache_clear()

from app.core import clock  # noqa: E402
from app.db import get_engine, get_session  # noqa: E402


def alembic_config(url: str = TEST_DATABASE_URL) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def reset_schema(engine: Engine) -> None:
    """Drop everything in eps_test and migrate to head."""
    engine.dispose()
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(alembic_config(), "head")


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    eng = get_engine()
    assert eng.url.database == "eps_test"
    reset_schema(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    outer = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        autoflush=False,
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.close()
        if outer.is_active:
            outer.rollback()
        connection.close()


@pytest.fixture
def committed_db(engine: Engine) -> Iterator[Engine]:
    """Engine whose sessions really commit; schema is rebuilt after the test."""
    yield engine
    reset_schema(engine)


@pytest.fixture
def app_instance():
    from app.main import create_app

    return create_app()


@pytest.fixture
def client(app_instance, db_session: Session) -> Iterator[TestClient]:
    app_instance.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app_instance) as test_client:
        yield test_client
    app_instance.dependency_overrides.clear()


@dataclass
class FrozenClock:
    current: datetime

    def advance(self, **kwargs: float) -> datetime:
        self.current = self.current + timedelta(**kwargs)
        return self.current


@pytest.fixture
def frozen_clock() -> Iterator[FrozenClock]:
    fc = FrozenClock(datetime(2026, 11, 23, 9, 0, tzinfo=UTC))
    clock.set_now(lambda: fc.current)
    try:
        yield fc
    finally:
        clock.set_now(None)


# ----------------------------------------------------------------------------- providers

@pytest.fixture(autouse=True)
def fake_providers():
    """Default: in-memory adapters, so no test reaches the network by accident."""
    from app.modules.payments.providers import registry
    from app.modules.payments.providers.base import ProviderKind
    from app.modules.payments.providers.fake import FakeProviderAdapter

    adapters = {
        "BANK": FakeProviderAdapter("BANK"),
        "GATEWAY": FakeProviderAdapter(
            "GATEWAY", supported_kinds=frozenset({ProviderKind.FUNDING, ProviderKind.REFUND})),
    }
    registry.override(adapters)
    yield adapters
    registry.reset()


def mock_settings(delay: float = 1.5):
    from mock_providers.config import MockSettings

    s = get_settings()
    return MockSettings(  # type: ignore[call-arg]
        MOCK_DATABASE_URL=MOCK_TEST_DATABASE_URL,
        PROVIDER_BANK_HMAC_SECRET=s.PROVIDER_BANK_HMAC_SECRET,
        PROVIDER_GATEWAY_HMAC_SECRET=s.PROVIDER_GATEWAY_HMAC_SECRET,
        TIMEOUT_MODE_DELAY_SECONDS=delay,
        _env_file=None,
    )


def reset_mock_db(app) -> None:
    with app.state.sessionmaker() as s:
        s.execute(text("TRUNCATE sent_callbacks, instructions, voided_references, "
                       "provider_settings CASCADE"))
        s.commit()


class CallbackRecorder:
    """Stand-in for EPS when testing the mock service alone."""

    def __init__(self, status_code: int = 200) -> None:
        self.calls: list[dict] = []
        self.status_code = status_code

    def post(self, url, content, headers):
        self.calls.append({"url": url, "body": content, "headers": dict(headers)})

        class _Resp:
            status_code = self.status_code

            @staticmethod
            def json():
                return {"received": True}

        return _Resp()


@pytest.fixture
def mock_app():
    from mock_providers.main import create_app

    recorder = CallbackRecorder()
    application = create_app(mock_settings(delay=0.3), callback_client=recorder)
    reset_mock_db(application)
    application.state.recorder = recorder
    return application


@pytest.fixture(scope="session")
def mock_server():
    """The simulated providers as a REAL HTTP server (real timeouts) in a thread."""
    import socket
    import threading
    import time
    from types import SimpleNamespace

    import uvicorn

    from mock_providers.main import create_app

    application = create_app(mock_settings(delay=1.5), callback_client=CallbackRecorder())
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(application, host="127.0.0.1", port=port,
                                           log_level="warning", lifespan="off", ws="none"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started, "mock provider server did not start"
    yield SimpleNamespace(app=application, url=f"http://127.0.0.1:{port}")
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def live_providers(mock_server, client):
    """Real Bank/Gateway adapters -> live mock server; mock callbacks -> EPS test client."""
    import httpx

    from app.modules.payments.providers import registry
    from app.modules.payments.providers.bank import BankAdapter
    from app.modules.payments.providers.gateway import GatewayAdapter

    s = get_settings()
    reset_mock_db(mock_server.app)
    mock_server.app.state.callback_client = client
    http = httpx.Client()
    common = {"timeout": 0.7, "max_age": s.PROVIDER_SIGNATURE_MAX_AGE_SECONDS, "client": http}
    registry.override({
        "BANK": BankAdapter(base_url=f"{mock_server.url}/bank",
                            secret=s.PROVIDER_BANK_HMAC_SECRET, **common),
        "GATEWAY": GatewayAdapter(base_url=f"{mock_server.url}/gateway",
                                  secret=s.PROVIDER_GATEWAY_HMAC_SECRET, **common),
    })
    control = httpx.Client(base_url=mock_server.url, timeout=30)
    yield control
    control.close()
    http.close()
