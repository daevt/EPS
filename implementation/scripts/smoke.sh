#!/usr/bin/env bash
# One-command deployment smoke test (T160). Exits non-zero on any failure.
#
#   scripts/smoke.sh            # build + start the stack, verify, seed demo accounts
#   KEEP_RUNNING=0 scripts/smoke.sh   # also stop the stack afterwards
#
# Requires: Docker with the compose plugin, curl, python3.
set -euo pipefail
cd "$(dirname "$0")/.."

API=http://localhost:8000/api/v1
MOCK=http://localhost:8100
WEB=http://localhost:5173
PY=${PYTHON:-python3}

step() { printf '\n==> %s\n' "$*"; }
fail() { printf 'SMOKE FAILED: %s\n' "$*" >&2; exit 1; }

wait_for() {  # url, name, seconds
  local url=$1 name=$2 deadline=$((SECONDS + ${3:-180}))
  until curl -fsS -o /dev/null "$url"; do
    (( SECONDS < deadline )) || fail "$name not ready at $url"
    sleep 3
  done
  echo "ok: $name"
}

json() { "$PY" -c "import json,sys; print(json.load(sys.stdin)$1)"; }

step "Preparing env files (generated secrets, never overwritten)"
"$PY" scripts/init_env.py

step "Building and starting the stack"
docker compose up -d --build

step "Waiting for services"
wait_for "$API/health/ready" "backend readiness (DB reachable)"
wait_for "$MOCK/health" "simulated providers"
wait_for "$WEB/" "frontend"
wait_for "$WEB/simulator.html" "simulator console"

step "Checking migrations are at head"
current=$(docker compose exec -T backend alembic current 2>/dev/null | tail -1)
echo "$current"
[[ "$current" == *"(head)"* ]] || fail "database is not at the migration head"

step "Checking the API answers through the frontend proxy"
curl -fsS "$WEB/api/v1/health" | grep -q '"ok"' || fail "frontend proxy to the API"
code=$(curl -s -o /dev/null -w '%{http_code}' "$API/escrows")
[[ "$code" == 401 ]] || fail "protected route answered $code instead of 401"

step "Seeding an Admin (credentials printed once)"
docker compose exec -T backend python -m app.cli seed-admin \
  --login "smoke-admin-$RANDOM@eps.local" --name "Smoke Admin"

step "Registering a Seller through the API (real TOTP enrolment) and seeding a Merchant"
seller="smoke-seller-$RANDOM@demo.local"
enrol=$(curl -fsS -X POST "$API/auth/register" -H 'Content-Type: application/json' \
  -d "{\"login_identifier\":\"$seller\",\"display_name\":\"Smoke Seller\",\"password\":\"Correct-Horse-9\"}")
token=$(echo "$enrol" | json '["enrollment_token"]')
uri=$(echo "$enrol" | json '["otpauth_uri"]')
totp=$("$PY" scripts/totp.py "$uri")
curl -fsS -X POST "$API/auth/register/verify-mfa" -H 'Content-Type: application/json' \
  -d "{\"enrollment_token\":\"$token\",\"code\":\"$totp\"}" | grep -q ACTIVE \
  || fail "seller activation"
docker compose exec -T backend python -m app.cli seed-merchant \
  --name "Smoke Marketplace" --seller-login "$seller"

step "SMOKE PASSED — EPS: $WEB  ·  Simulator: $WEB/simulator.html  ·  API docs: http://localhost:8000/api/docs"
if [[ "${KEEP_RUNNING:-1}" == 0 ]]; then docker compose down; fi
