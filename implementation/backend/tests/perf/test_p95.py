"""T158 — SC-007: p95 response time ≤ 2 s for list, detail and create.

Runs only when ``EPS_RUN_PERF=1`` (marker ``perf``). The backend runs as a SEPARATE uvicorn
process against the test database (not in the test process), with 1,000 seeded escrows;
20 concurrent signed-in clients issue a mix of list / detail / create requests for
``EPS_PERF_SECONDS`` (default 60). Results are written to ``docs/perf/p95-latest.json``.
"""

import json
import os
import random
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy.orm import Session

from tests.factories import current_code, make_escrow, make_user

pytestmark = [
    pytest.mark.perf,
    pytest.mark.skipif(os.environ.get("EPS_RUN_PERF") != "1", reason="set EPS_RUN_PERF=1"),
]
BACKEND = Path(__file__).resolve().parents[2]
RESULTS = BACKEND.parent / "docs" / "perf" / "p95-latest.json"
CLIENTS, ESCROWS = 20, 1000
SECONDS = int(os.environ.get("EPS_PERF_SECONDS", "60"))
P95_LIMIT_S = 2.0


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(committed_db):
    port = _free_port()
    env = {**os.environ, "DATABASE_URL": os.environ["DATABASE_URL"],
           "RESULT_SWEEPER_ENABLED": "false"}
    proc = subprocess.Popen(  # noqa: S603 - fixed argv, test-only
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port),
         "--log-level", "warning"], cwd=BACKEND, env=env)
    base = f"http://127.0.0.1:{port}/api/v1"
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.2)
    else:
        proc.kill()
        pytest.fail("backend did not start")
    yield base
    proc.terminate()
    proc.wait(10)


def _login(base: str, user) -> httpx.Client:
    c = httpx.Client(base_url=base, timeout=30)
    r = c.post("/auth/login", json={"login_identifier": user.login, "password": user.password})
    r = c.post("/auth/login/mfa", json={"challenge_token": r.json()["challenge_token"],
                                        "code": current_code(user.totp_secret)})
    assert r.status_code == 200, r.text
    c.headers["X-CSRF-Token"] = c.cookies["eps_csrf"]
    return c


def _p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[max(0, int(len(ordered) * 0.95) - 1)] if ordered else 0.0


def test_p95_under_two_seconds(committed_db, server):
    with Session(committed_db, expire_on_commit=False) as s:
        users = [make_user(s) for _ in range(CLIENTS)]
        own: dict[int, list[str]] = {i: [] for i in range(CLIENTS)}
        for n in range(ESCROWS):
            b, sl = n % CLIENTS, (n + 1) % CLIENTS
            e = make_escrow(s, buyer=users[b], seller=users[sl], amount_vnd=1000 + n)
            own[b].append(str(e.id))
        s.commit()

    clients = [_login(server, u) for u in users]
    samples: dict[str, list[float]] = {"list": [], "detail": [], "create": []}
    errors: list[str] = []
    lock = threading.Lock()
    stop = time.time() + SECONDS

    def worker(i: int):
        rnd = random.Random(i)
        c = clients[i]
        while time.time() < stop:
            op = rnd.choices(["list", "detail", "create"], weights=[4, 4, 2])[0]
            t0 = time.perf_counter()
            if op == "list":
                r = c.get("/escrows", params={"limit": 20})
            elif op == "detail":
                r = c.get(f"/escrows/{rnd.choice(own[i])}")
            else:
                r = c.post("/escrows", headers={"Idempotency-Key": f"perf-{uuid.uuid4()}"},
                           json={"seller_login_identifier": users[(i + 1) % CLIENTS].login,
                                 "transaction_type": "GOODS", "amount_vnd": 5000,
                                 "deliverable_description": "perf", "acceptance_criteria": "ok"})
            elapsed = time.perf_counter() - t0
            with lock:
                samples[op].append(elapsed)
                if r.status_code >= 400:
                    errors.append(f"{op} {r.status_code}")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(CLIENTS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(SECONDS + 60)
    for c in clients:
        c.close()

    all_samples = [v for vs in samples.values() for v in vs]
    report = {
        "clients": CLIENTS, "seeded_escrows": ESCROWS, "seconds": SECONDS,
        "requests": len(all_samples), "errors": len(errors),
        "p95_seconds": {op: round(_p95(vs), 4) for op, vs in samples.items()},
        "p95_overall_seconds": round(_p95(all_samples), 4),
        "max_seconds": round(max(all_samples), 4) if all_samples else 0,
        "throughput_rps": round(len(all_samples) / SECONDS, 1),
    }
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    assert not errors, errors[:10]
    assert report["p95_overall_seconds"] <= P95_LIMIT_S
    assert all(v <= P95_LIMIT_S for v in report["p95_seconds"].values())
