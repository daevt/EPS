#!/usr/bin/env bash
# Single quality gate (T164). Exits non-zero on the first failure.
#
#   scripts/check.sh              # everything (≈ 6–8 min; includes the 100-iteration race suite)
#   QUICK=1 scripts/check.sh      # race suite at 10 iterations
#
# Needs PostgreSQL with the eps_test / eps_mock_test databases (see docs/setup.md).
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -x backend/.venv/Scripts/python.exe ]]; then BIN=backend/.venv/Scripts   # Windows venv
elif [[ -x backend/.venv/bin/python ]]; then BIN=backend/.venv/bin             # Linux/macOS venv
else BIN=""; fi                                                                # e.g. inside Docker
run() { if [[ -n "$BIN" ]]; then "$ROOT/$BIN/$1" "${@:2}"; else "$@"; fi; }
ROOT=$(pwd)
[[ "${QUICK:-0}" == 1 ]] && export EPS_RACE_ITERATIONS=10

step() { printf '\n==> %s\n' "$*"; }

step "Lint (ruff): backend, simulated providers, scripts"
(cd backend && run ruff check app mock_providers tests alembic)
run ruff check scripts --config backend/pyproject.toml

step "Migrations match the models (alembic check)"
(cd backend && run alembic check)

step "Backend tests incl. architecture rules, concurrency (${EPS_RACE_ITERATIONS:-100} iterations), e2e"
(cd backend && run python -m pytest -q -p no:cacheprovider --cov=app --cov-report=term \
  --cov-fail-under=80)

step "Per-module coverage gate ≥ 90 % (escrow, payments, refunds, disputes)"
for module in escrow payments refunds disputes; do
  (cd backend && run python -m coverage report --include="app/modules/$module/*" \
    --fail-under=90 > /dev/null) || { echo "coverage of $module is below 90 %"; exit 1; }
  echo "ok: app/modules/$module"
done

step "Frontend: typecheck, tests, production build (both bundles)"
(cd frontend && npx tsc -b --noEmit && npx vitest run && npm run build >/dev/null)

step "ALL CHECKS PASSED"
