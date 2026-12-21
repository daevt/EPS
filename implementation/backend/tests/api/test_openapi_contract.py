"""T132 — design contract (contracts/openapi.yaml) <-> generated /api/v1/openapi.json."""

import re
from pathlib import Path

import pytest
import yaml

CONTRACT = (Path(__file__).resolve().parents[3] / "specs" / "001-eps-mvp-escrow" / "contracts"
            / "openapi.yaml")
METHODS = {"get", "post", "put", "patch", "delete"}


def _norm(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path)


@pytest.fixture(scope="module")
def contract():
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def generated():
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        r = c.get("/api/v1/openapi.json")
        assert r.status_code == 200
        return r.json()


def _ops(doc, prefix=""):
    return {(m.upper(), _norm(prefix + p)): op for p, ms in doc["paths"].items()
            for m, op in ms.items() if m in METHODS}


def test_every_contract_operation_exists_with_same_path_method_and_id(contract, generated):
    server = contract["servers"][0]["url"]
    gen = _ops(generated)
    problems = []
    for key, op in _ops(contract, server).items():
        if key not in gen:
            problems.append(f"missing {key} ({op['operationId']})")
        elif gen[key].get("operationId") != op["operationId"]:
            problems.append(f"{key}: {gen[key].get('operationId')} != {op['operationId']}")
    assert problems == []


def test_security_requirements_match(contract, generated):
    server = contract["servers"][0]["url"]
    gen = _ops(generated)
    for key, op in _ops(contract, server).items():
        expected = sorted(k for s in op.get("security", []) for k in s)
        actual = sorted(k for s in gen[key].get("security", []) for k in s)
        assert actual == expected, key


def test_security_schemes_declared(generated):
    schemes = generated["components"]["securitySchemes"]
    assert {"humanSession", "merchantBasic", "providerSignature"} <= set(schemes)
    assert schemes["merchantBasic"] == {**schemes["merchantBasic"], "type": "http",
                                        "scheme": "basic"}
    assert (schemes["humanSession"]["in"], schemes["humanSession"]["name"]) == ("cookie",
                                                                                "eps_session")


def test_operation_ids_are_unique(generated):
    ids = [op["operationId"] for op in _ops(generated).values()]
    assert len(ids) == len(set(ids))


def test_no_undocumented_mutating_operations(contract, generated):
    """Every POST/PUT/PATCH/DELETE the app documents is in the design contract."""
    server = contract["servers"][0]["url"]
    designed = set(_ops(contract, server))
    extra = [k for k in _ops(generated) if k[0] != "GET" and k not in designed]
    assert extra == []
