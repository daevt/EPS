# Quickstart Validation Results (T163)

**Date**: 2026-11-25 · **Outcome**: 19 / 19 scenarios PASS (V1–V19) · **Open**: Docker run and
in-browser click-through (see §4)

## 1. Environment

| Item | Value |
|---|---|
| Stack | **Native processes**, not Docker. Docker is not installed on the validation machine (Windows 11; WSL2 Ubuntu has no Docker either). |
| Database | PostgreSQL 16 (Windows service), databases `eps` and `eps_mock`, migrated to `0008_disputes (head)` |
| EPS backend | `uvicorn app.main:app --port 8000`, sweeper **enabled** (`RESULT_SWEEPER_ENABLED=true`, 120 s result wait, 15 s interval) |
| Simulated providers | `uvicorn mock_providers.main:app --port 8100` (separate service and database) |
| Frontend | `vite --port 5173` (EPS app and `simulator.html`, with the `/api` and `/mock-api` proxies) |

Same-stack smoke checks (T160 steps without the container layer) all passed:
- API readiness with the database;
- simulated providers' health;
- frontend and Simulator pages return 200;
- API and mock calls work through the frontend proxy;
- a protected route without a session returns 401;
- `alembic current` reports head.

## 2. How the scenarios were executed

`scripts/run_quickstart.py` drives every scenario over HTTP. It makes the same calls the EPS web
UI makes, and drives the simulated providers through the same control API the Simulator
console's buttons use.

- **Users:** ordinary users are **registered through the API with real TOTP enrolment** and
  sign in with password plus a code.
- **Privileged accounts:** the Admin and Merchant clients are pre-provisioned with the operator
  CLI, exactly as in quickstart §3.
- **V16:** the database `UPDATE` check uses a direct PostgreSQL connection.
- **V19:** the simulated-provider service was **actually stopped** between the `v19-setup` and
  `v19-decide` phases, then restarted for `v19-finish`.

```bash
python scripts/run_quickstart.py all --out results.md          # V1–V18
python scripts/run_quickstart.py v19-setup                     # providers running
#   ... stop the simulated providers ...
python scripts/run_quickstart.py v19-decide                    # providers stopped
#   ... start the simulated providers ...
python scripts/run_quickstart.py v19-finish --out results-v19.md
# Docker: add --cli "docker compose exec -T backend python -m app.cli"
```

## 3. Results

Runs `f2909b` (V1–V18) and `68dd88` (V19).

| # | Scenario | Result | Evidence |
|---|---|---|---|
| V1 | Happy path → RELEASED | PASS | AWAITING_SELLER → AWAITING_FUNDING → FUNDING_PENDING → HELD → DELIVERED → RELEASE_PENDING → RELEASED; release instruction sent to the Seller's `SIM-BANK-147767682740` |
| V2 | Services require evidence | PASS | No file → 422 `EVIDENCE_REQUIRED`; with a PDF → DELIVERED |
| V3 | Timeout ≠ failure | PASS | Bank in TIMEOUT mode: attempt UNKNOWN, escrow FUNDING_PENDING, no CANCEL/FUND actions offered; cancel → 409 `FUNDING_UNRESOLVED` |
| V4 | Late callback | PASS | Held callback delivered → `APPLIED`; HELD exactly once |
| V5 | Duplicate callback | PASS | Resend and resend-with-new-id → `DUPLICATE` ×2; audit shows APPLIED, DUPLICATE, DUPLICATE; one SUCCEEDED attempt |
| V6 | Confirmed funding failure | PASS | Bank FAILED → AWAITING_FUNDING (FUND offered) → funded via Gateway → HELD |
| V7 | Mutual refund via original source | PASS | REFUND_PENDING → REFUNDED; refund instruction sent to the Gateway with the original token `SIM-GW-TOK-0be882f0578165b7` |
| V8 | Self-approval blocked | PASS | Proposer accepting own proposal → 403 `SELF_APPROVAL` |
| V9 | Dispute invalidates proposal | PASS | Proposal INVALIDATED; the only remaining action is SUBMIT_EVIDENCE |
| V10 | Stale evidence revision | PASS | Decision on revision 1 → 409 `STALE_EVIDENCE_REVISION`; on revision 2 → 202 |
| V11 | Failed payout + retry | PASS | First payout FAILED (escrow stays RELEASE_PENDING) → one linked retry → RELEASED |
| V12 | Unknown payout → query | PASS | UNKNOWN → Admin status query `APPLIED` → RELEASED; the late callback afterwards → `DUPLICATE` |
| V13 | No manual success | PASS | All 38 API paths inspected: none sets SUCCEEDED/HELD/RELEASED/REFUNDED (UI side: frontend tests T150/T152) |
| V14 | Merchant isolation | PASS | Create 201; GET 200 with the 8 minimal fields; another client 404; human-created escrow 404; human login with client credentials 401 |
| V15 | Policy snapshot | PASS | Old escrow keeps snapshot v1 (text-only delivery accepted); new escrow v2 (text-only → 422); policy flags restored afterwards |
| V16 | Audit immutability & secrets | PASS | 14 ordered events, no secrets in the output; SQL `UPDATE audit_logs` rejected: "audit_logs is append-only (UPDATE blocked)" |
| V17 | Lockout | PASS | Wrong passwords → 401, 401, 401, 401, then 423 on the 5th; the correct password is then also 423 `ACCOUNT_LOCKED` |
| V18 | Never-answered instruction | PASS | The live sweeper moved PENDING → UNKNOWN (audit `ATTEMPT_UNKNOWN`, actor SYSTEM); escrow stays RELEASE_PENDING |
| V19 | Lost instruction → voided reference → one retry | PASS | Decision while providers were down → UNKNOWN; after timeout + grace, status query NOT_FOUND → FAILED; one retry → RELEASED; replaying the original instruction → 409 `REFERENCE_VOIDED`; exactly one successful payout |

## 4. Defects found during validation

| Defect | Found by | Status |
|---|---|---|
| `python -m app.cli` did not register the escrow models. Every audited CLI command (`seed-admin`, `seed-merchant`, `reset-mfa`, `rotate-merchant-secret`, `disable-merchant`) failed with `NoReferencedTableError` in a real deployment. In-process tests had masked it. | First run of this validation | **Fixed**: the CLI imports `app.models_registry`. Regression test `tests/integration/test_cli_subprocess.py` runs the CLI as a fresh process; it was verified to fail without the fix. |
| `docker-compose.yml` required a non-existent `frontend/.env`, so `docker compose up` would abort. | T160 review | **Fixed** (variables set inline). Docker run still pending. |
| The only `.dockerignore` was at the repo root, which doesn't apply to the `./backend` and `./frontend` build contexts. The frontend image would have copied host `node_modules` over the Linux ones. | T160 review | **Fixed** (per-context `.dockerignore`). Docker run still pending. |
| `backend/.env.example` holds placeholder secrets, and the MFA key would crash a clean start. | T160 review | **Fixed**: `scripts/init_env.py` generates both env files with valid, matching secrets (verified). |

## 5. Still to be done by a person with Docker and a browser

1. Run `scripts/smoke.sh` on a machine with Docker. This verifies T005–T007 and T160 in
   containers (healthchecks, entrypoint migrations, non-root user, bind-mounted hot reload).
2. Click through V1, V3, V6, V9, V10 and V13 in the web UI and the Simulator console. The
   same behaviour is covered by the HTTP run above and by 93 frontend tests, but no human has
   clicked through the screens yet.
