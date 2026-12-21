"""T023 — module boundary rules from plan.md §1.2, enforced by static analysis (AST).

Implemented with the standard library instead of import-linter: the rules include
attribute-assignment checks import-linter cannot express, and new modules are picked up
automatically without editing a contract file.
"""

import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
APP = BACKEND / "app"
MODULES = APP / "modules"
MOCK = BACKEND / "mock_providers"


def _py_files(root: Path):
    return [p for p in root.rglob("*.py") if "__pycache__" not in p.parts]


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
            names.extend(f"{node.module}.{a.name}" for a in node.names)
    return names


def _module_of(path: Path) -> str | None:
    try:
        return path.relative_to(MODULES).parts[0]
    except ValueError:
        return None


def test_no_cross_module_repository_imports():
    violations = []
    for f in _py_files(MODULES):
        own = _module_of(f)
        for name in _imports(f):
            parts = name.split(".")
            if parts[:2] == ["app", "modules"] and len(parts) >= 4 and parts[3] == "repository":
                if parts[2] != own:
                    violations.append(f"{f.relative_to(BACKEND)} -> {name}")
    assert not violations, violations


def test_routers_import_only_own_service_schemas_deps_and_core():
    # Other modules' ``deps`` (auth/merchant principals) and ``schemas`` (shared response
    # contracts such as EscrowDetail) may be used; never their services, repositories,
    # models or other internals.
    allowed_foreign = {"deps", "schemas"}
    violations = []
    for f in MODULES.rglob("*router.py"):
        own = _module_of(f)
        for name in _imports(f):
            parts = name.split(".")
            if parts[:2] != ["app", "modules"] or len(parts) < 4:
                continue
            target_module, target_file = parts[2], parts[3]
            if target_module == own:
                if target_file in {"repository", "models"}:
                    violations.append(f"{f.relative_to(BACKEND)} -> {name}")
            elif target_file not in allowed_foreign:
                violations.append(f"{f.relative_to(BACKEND)} -> {name}")
    assert not violations, violations


def test_provider_adapters_have_no_database_access():
    providers = MODULES / "payments" / "providers"
    violations = []
    for f in _py_files(providers) if providers.exists() else []:
        for name in _imports(f):
            if name.startswith("app.db") or ".repository" in name or name.startswith("sqlalchemy"):
                violations.append(f"{f.relative_to(BACKEND)} -> {name}")
    assert not violations, violations


def test_mock_providers_never_import_eps_app():
    violations = [
        f"{f.relative_to(BACKEND)} -> {name}"
        for f in _py_files(MOCK)
        for name in _imports(f)
        if name == "app" or name.startswith("app.")
    ]
    assert not violations, violations


def _attribute_assignments(path: Path, attr: str) -> list[ast.AST]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AugAssign | ast.AnnAssign):
            targets = [node.target]
        for t in targets:
            if isinstance(t, ast.Attribute) and t.attr == attr:
                found.append(node)
    return found


def test_only_state_machine_assigns_escrow_state():
    allowed = MODULES / "escrow" / "state_machine.py"
    violations = [
        str(f.relative_to(BACKEND))
        for f in _py_files(MODULES)
        if f != allowed and _attribute_assignments(f, "state")
    ]
    assert not violations, violations


FINAL_ATTEMPT_STATUSES = {"SUCCEEDED", "FAILED"}


def _assigns_final_status(node: ast.AST) -> bool:
    value = getattr(node, "value", None)
    if isinstance(value, ast.Constant) and value.value in FINAL_ATTEMPT_STATUSES:
        return True
    if isinstance(value, ast.Attribute) and value.attr in FINAL_ATTEMPT_STATUSES:
        return True
    return isinstance(value, ast.Name) and value.id in FINAL_ATTEMPT_STATUSES


def test_only_confirmation_service_finalizes_payment_attempts():
    allowed = MODULES / "payments" / "confirmation.py"
    violations = [
        str(f.relative_to(BACKEND))
        for f in _py_files(MODULES)
        if f != allowed
        and any(_assigns_final_status(n) for n in _attribute_assignments(f, "status"))
    ]
    assert not violations, violations
