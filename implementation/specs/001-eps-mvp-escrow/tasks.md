---
description: "Implementation task list for the EPS MVP"
---

# Tasks: EPS MVP — Academic Escrow Payment Simulation

**Input**: Design documents from `specs/001-eps-mvp-escrow/`
([plan.md](plan.md), [spec.md](spec.md), [data-model.md](data-model.md),
[contracts/openapi.yaml](contracts/openapi.yaml),
[contracts/payment-providers.md](contracts/payment-providers.md), [research.md](research.md),
[quickstart.md](quickstart.md))

**Tests**: Requested. Each task names its required tests; Phase 10 adds cross-cutting suites
(authorization matrix, concurrency, idempotency, end-to-end, performance).

**Organization**: The 10 phases requested by the project owner. Story labels map tasks to spec
user stories for traceability:

| Label | Spec user story |
|---|---|
| US1 | Account access (U1–U3) |
| US2 | Create, accept, fund (B1, S1, B2, B3, P1) |
| US3 | Deliver and release (S2, B4, P2) |
| US4 | Track escrows (U4) |
| US5 | Mutual full refund (U7, U8, P3) |
| US6 | Disputes and Admin resolution (U5, U6, A1) |
| US7 | Reconciliation (A5) |
| US8 | Merchant integration (B1.API, U4.API) |
| US9 | Policy, analytics, audit (A2, A3, A4) |

## Format

```text
- [ ] T### [P?] [US?] Description with file path
  - Result: expected outcome
  - Deps: task IDs that must be complete · Modules: affected modules
  - AC: acceptance criteria (spec AC/FR references)
  - Tests: required test file(s)
```

- **[P]**: parallelizable — different files and no dependency on an incomplete task.
- Tasks without [P] run sequentially in ID order within their phase.
- Paths follow [plan.md › Project Structure](plan.md#project-structure): `backend/app/…`,
  `backend/mock_providers/…`, `backend/tests/…`, `frontend/src/…`.

---

## Phase 1: Project Foundation

**Purpose**: Runnable skeleton, database, migrations, configuration, cross-cutting core
(errors, idempotency, audit, locking, notifications) and test infrastructure.
**Blocks all later phases.**

### 1a. Repository and tooling

- [X] T001 Create repository skeleton: `backend/`, `backend/app/`, `backend/app/core/`, `backend/app/modules/`, `backend/mock_providers/`, `backend/tests/{unit,integration,api,payments,concurrency,migrations,e2e,perf}/`, `frontend/`, `docker/postgres-init/`, `docs/`, root `.gitignore` (ignores `.env`, `*.env`, `node_modules`, `__pycache__`, `.venv`, coverage output) and root `README.md` stub
  - Result: Directory tree matches plan.md; `.env` files can never be committed
  - Deps: — · Modules: repo
  - AC: All directories exist; `git check-ignore backend/.env` succeeds
  - Tests: none (structural)

- [X] T002 [P] Create `backend/pyproject.toml` with Python 3.12 and pinned deps: fastapi 0.115.x, pydantic 2.x, pydantic-settings, sqlalchemy 2.0.x, psycopg[binary] 3.x, alembic 1.13.x, argon2-cffi, pyotp, cryptography, httpx, segno, filetype, python-multipart, uvicorn; dev: pytest 8, pytest-cov, ruff, import-linter; ruff + pytest config (markers `concurrency`, `slow`, `perf`)
  - Result: `pip install -e .[dev]` succeeds in the backend image
  - Deps: T001 · Modules: backend build
  - AC: Versions match research.md R1; `ruff check` runs clean on empty package
  - Tests: none (tooling)

- [X] T003 [P] Scaffold `frontend/` with Vite 5 + React 18 + TypeScript 5: `package.json` (react-router-dom 6, @tanstack/react-query 5, tailwindcss 3, vitest 2, @testing-library/react 16, @testing-library/user-event, msw, openapi-typescript), `vite.config.ts` with two entries (`index.html`, `simulator.html`) and dev proxy `/api`→`http://backend:8000`, `/mock-api`→`http://mock-providers:8100`, `tailwind.config.ts`, `tsconfig.json` (strict)
  - Result: `npm run dev` serves both pages; `npm run build` emits two bundles
  - Deps: T001 · Modules: frontend build
  - AC: research.md R13 multi-page build; strict TS enabled
  - Tests: `npm run typecheck` passes

- [X] T004 [P] Write `docker/postgres-init/01-create-databases.sql` creating databases `eps`, `eps_test`, `eps_mock` owned by role `eps`
  - Result: Fresh `db` container has all three databases
  - Deps: T001 · Modules: infra
  - AC: `psql -l` lists the three DBs
  - Tests: verified in T160

- [ ] T005 [P] Write `backend/Dockerfile` (python:3.12-slim, non-root user, installs package, entrypoint script `backend/docker-entrypoint.sh` running `alembic upgrade head` then `uvicorn app.main:app`; alternate command for `mock_providers.main:app`)
  - Result: One image serves both backend and mock-providers
  - Deps: T002 · Modules: infra
  - AC: Container runs as non-root; migrations run before the server starts
  - Tests: verified in T160
  - Impl note: Written; not yet verified — Docker is not installed on the dev machine (PostgreSQL 16 runs natively). Verify in T159.

- [ ] T006 [P] Write `frontend/Dockerfile` (node:20-alpine, `npm ci`, `npm run dev -- --host`)
  - Result: Frontend container serves Vite dev server on 5173
  - Deps: T003 · Modules: infra
  - AC: Hot reload works through bind mount
  - Tests: verified in T160
  - Impl note: Written; not yet verified (no Docker). Verify in T159.

- [ ] T007 Write `docker-compose.yml` with services `db` (postgres:16, `pg_isready` healthcheck, volume `pgdata`, init dir mount), `backend` (8000, depends_on db healthy, volume `evidence:/data/evidence`, env_file `backend/.env`), `mock-providers` (same image, 8100, env_file `mock_providers.env`), `frontend` (5173)
  - Result: `docker compose up --build` starts all four services
  - Deps: T004, T005, T006 · Modules: infra
  - AC: plan.md §7.1 table satisfied; services restart cleanly
  - Tests: verified in T160
  - Impl note: Written with container-hostname overrides for backend env; not yet verified (no Docker). Verify in T159.

- [X] T008 [P] Create env templates `backend/.env.example`, `mock_providers.env.example`, `frontend/.env.example` with exactly the variables in plan.md §7.2 and placeholder secrets (`change-me-…`)
  - Result: Copying templates yields a working local config
  - Deps: T001 · Modules: config
  - AC: No real secret values; every variable read by T009 is present
  - Tests: `tests/unit/test_config.py` (T009) loads `.env.example` successfully

### 1b. Backend core

- [X] T009 Implement settings in `backend/app/config.py` (pydantic-settings) for every variable in `backend/.env.example`; validate `MFA_ENCRYPTION_KEY` is a valid Fernet key outside `APP_ENV=local` and that limits are positive
  - Result: Single typed `Settings` object, cached
  - Deps: T002, T008 · Modules: core
  - AC: Invalid key or missing required var fails fast at startup
  - Tests: `backend/tests/unit/test_config.py`

- [X] T010 Implement `backend/app/db.py`: SQLAlchemy 2.0 engine (psycopg 3, READ COMMITTED), `SessionLocal`, `get_session` dependency, `transaction(session)` context manager that commits or rolls back; declarative `Base` with constraint naming convention in `backend/app/models_base.py`
  - Result: Services can open explicit transactions; constraint names are deterministic
  - Deps: T009 · Modules: core
  - AC: Naming convention `ix_/uq_/ck_/fk_/pk_` applied
  - Tests: `backend/tests/integration/test_db_session.py`

- [X] T011 Initialize Alembic in `backend/alembic/` (`env.py` reads `Settings.DATABASE_URL`, imports all module models via `backend/app/models_registry.py`, `compare_type=True`) and `backend/alembic.ini`
  - Result: `alembic revision --autogenerate` and `upgrade head` work
  - Deps: T010 · Modules: migrations
  - AC: Empty head migration applies to `eps` and `eps_test`
  - Tests: T022

- [X] T012 Implement `backend/app/core/errors.py` (DomainError base with `code`, `status`, subclasses `NotFound`, `Forbidden`, `Conflict(code)`, `ValidationFailed`, `Locked`, `Unavailable`) and app factory `backend/app/main.py` registering problem+json handlers (RFC 9457 with `correlation_id`), request-id middleware, router mounting under `/api/v1`, Swagger at `/api/docs`, OpenAPI at `/api/v1/openapi.json`; map `IntegrityError` on known constraint names to `409` codes
  - Result: Every error response is `application/problem+json` with a stable `code`
  - Deps: T010 · Modules: core
  - AC: plan.md §4.2 status mapping; unknown errors return 500 without stack traces
  - Tests: `backend/tests/unit/test_errors.py`

- [X] T013 [P] Implement health endpoints `GET /api/v1/health` (liveness) and `GET /api/v1/health/ready` (DB `SELECT 1`) in `backend/app/modules/health/router.py`; `GET /health` in `backend/mock_providers/main.py` (minimal app factory)
  - Result: Compose healthchecks and smoke checks can probe services
  - Deps: T012 · Modules: health, mock_providers
  - AC: Ready returns 503 when DB unreachable
  - Tests: `backend/tests/api/test_health.py`

- [X] T014 [P] Implement `backend/app/core/security.py` (secure random tokens, SHA-256 helper, Argon2id hasher instance, HMAC-SHA256 sign/verify with constant-time compare, Fernet encrypt/decrypt) and `backend/app/core/clock.py` (injectable `now()`)
  - Result: Shared cryptographic primitives with no business logic
  - Deps: T009 · Modules: core
  - AC: research.md R7/R9/R4 primitives available
  - Tests: `backend/tests/unit/test_security.py`

- [X] T015 [P] Implement `backend/app/core/locking.py`: `lock_row(session, Model, id)` issuing `SELECT … FOR UPDATE`, raising `NotFound`; documented lock order escrow → payment_attempts → refund_proposals → disputes
  - Result: One helper used by every state-changing command
  - Deps: T010 · Modules: core
  - AC: data-model.md §8.1 lock order documented in docstring
  - Tests: `backend/tests/integration/test_locking.py` (second session blocks until first commits)

- [X] T016 Implement audit module: `backend/app/modules/audit/models.py` (`audit_logs`: `id bigint identity` PK, `occurred_at`, `actor_type ∈ {GUEST, USER, ADMIN, MERCHANT, PROVIDER, SYSTEM}`, `actor_id`, `event_type`, `escrow_id` nullable, `entity_type`, `entity_id`, `previous_state`, `new_state`, `reason`, `correlation_id NOT NULL`, `details jsonb NOT NULL`; indexes `(escrow_id, occurred_at)`, `(event_type, occurred_at)`, `(occurred_at)`), `sanitizer.py` (strips keys matching password/secret/token/code/otp), `service.py` (`record(session, …)` inside caller's transaction), and migration with trigger `audit_logs_append_only` raising on UPDATE/DELETE/TRUNCATE
  - Result: Append-only audit available to all modules
  - Deps: T011, T014 · Modules: audit
  - AC: FR-081, AS-19; UPDATE raises in PostgreSQL
  - Tests: `backend/tests/integration/test_audit_append_only.py`, `backend/tests/unit/test_audit_sanitizer.py`
  - Impl note: FK for audit_logs.escrow_id is deferred to the T046 migration (escrows table does not exist yet).

- [X] T017 Implement idempotency: model `idempotency_records` in `backend/app/core/idempotency_models.py` (`actor_type ∈ {USER, MERCHANT}`, `actor_id`, `scope`, `key` ≤ 128 chars, `request_hash char(64)`, `response_status`, `response_body jsonb`, `resource_id`; `UNIQUE (actor_type, actor_id, scope, key)`), migration, and `backend/app/core/idempotency.py` providing `idempotent(scope)` helper: requires `Idempotency-Key` header (8–128 chars), inserts record inside the business transaction (`ON CONFLICT DO NOTHING`), replays stored response with header `Idempotent-Replayed: true` when hash matches, raises `Conflict("IDEMPOTENCY_KEY_REUSED")` otherwise
  - Result: Uniform idempotency for every mutating endpoint
  - Deps: T012, T011 · Modules: core
  - AC: research.md R6; concurrent duplicate blocks then replays
  - Tests: `backend/tests/integration/test_idempotency_core.py`

- [X] T018 [P] Implement notifications module: `backend/app/modules/notifications/models.py` (`recipient_id` FK, `escrow_id` nullable, `type ∈ {ESCROW_CREATED, DELIVERY_RECORDED, REFUND_PROPOSED, REFUND_RESPONDED, DISPUTE_OPENED, DISPUTE_RESOLVED, ESCROW_STATE_CHANGED}`, `message`, `created_at`, `read_at` nullable; index `(recipient_id, read_at, created_at DESC)`), migration, `service.create(session, …)` (same transaction) and `service.mark_read` (router is T035 in Phase 2)
  - Result: Notification persistence and service (AS-7)
  - Deps: T011, T012 · Modules: notifications
  - AC: Only `read_at` updatable
  - Tests: `backend/tests/integration/test_notifications_service.py`
  - Impl note: FKs for notifications.recipient_id and .escrow_id are deferred: added in the T024 (users) and T046 (escrows) migrations. A trigger enforces that only read_at changes.

### 1c. Test infrastructure

- [X] T019 Implement `backend/tests/conftest.py`: migrate `eps_test` to head once per session; per-test connection with outer transaction + SAVEPOINT rollback; `committed_db` fixture that truncates all tables (except `policy_versions` seed) for concurrency tests; frozen/advanceable clock; factories in `backend/tests/factories.py` for users, admins (with permissions), merchant clients, escrows in any state (with consistent attempts); `FakeProviderAdapter` fixture placeholder; FastAPI `TestClient` with helpers to log in (TOTP from secret) and send CSRF + Idempotency-Key
  - Result: Fast, isolated, PostgreSQL-backed tests
  - Deps: T011, T012 · Modules: tests
  - AC: Tests never touch `eps`; suite parallel-safe within one process
  - Tests: self-validating (`backend/tests/integration/test_fixtures.py`)
  - Impl note: Entity factories and login/TOTP helpers are added with their models (T024+); committed_db rebuilds the schema instead of truncating because audit_logs blocks TRUNCATE.

- [X] T020 [P] Configure frontend tests: `frontend/vitest.config.ts` (jsdom), `frontend/src/test/setup.ts` (RTL matchers, MSW server lifecycle), `frontend/src/test/handlers.ts` (MSW base handlers)
  - Result: `npm run test` runs component tests with mocked API
  - Deps: T003 · Modules: frontend tests
  - AC: Sample test passes in CI mode (`--run`)
  - Tests: `frontend/src/test/smoke.test.tsx`

- [X] T021 [P] Implement `frontend/src/api/client.ts`: `apiFetch` adding `X-CSRF-Token` from `eps_csrf` cookie on mutating requests, `credentials: 'include'`, `useIdempotentMutation` hook generating one UUID `Idempotency-Key` per user action and reusing it on retry, problem+json parsing into `ApiProblem {status, code, detail, errors}`; npm script `gen:api` running openapi-typescript against `http://localhost:8000/api/v1/openapi.json` → `frontend/src/api/schema.d.ts`
  - Result: Single API client honoring CSRF and idempotency
  - Deps: T003 · Modules: frontend api
  - AC: plan.md §5.2 API client rules
  - Tests: `frontend/src/api/client.test.ts` (key reused on retry, new key per action, problem parsing)

- [X] T022 Implement migration test `backend/tests/migrations/test_upgrade_downgrade.py`: empty DB → head → `downgrade -1` → head; assert expected triggers, partial indexes and CHECK constraints exist via `pg_catalog` (list grows as later migrations land)
  - Result: Migrations proven reversible and complete
  - Deps: T011 · Modules: migrations
  - AC: plan.md §7.3 step 4
  - Tests: itself

- [X] T023 [P] Add architecture test `backend/tests/unit/test_architecture.py` (import-linter contracts in `backend/.importlinter`): routers import only own service/schemas/core; no module imports another module's `repository`; `payments.providers` imports nothing from `app.db` or repositories; only `escrow.state_machine` assigns `Escrow.state` (AST check); only `payments.confirmation` assigns `PaymentAttempt.status` final values
  - Result: Module boundaries from plan.md §1.2 are enforced automatically
  - Deps: T002 · Modules: tests
  - AC: Violations fail the suite
  - Tests: itself
  - Impl note: Implemented as stdlib AST checks (no import-linter dependency): import-linter cannot express the attribute-assignment rules.

**Checkpoint**: `docker compose up` healthy; empty app answers `/api/v1/health/ready`; tests run.

---

## Phase 2: Authentication and Authorization

**Purpose**: U1–U3, pre-provisioned Admin, RBAC with Admin permissions, resource ownership
primitives and Merchant client authentication.

- [X] T024 [US1] Create users models in `backend/app/modules/users/models.py` + migration: `users` (`login_identifier` unique on `lower(login_identifier)`, `display_name`, `password_hash`, `role ∈ {USER, ADMIN}`, `status ∈ {PENDING_MFA_ENROLLMENT, ACTIVE, DISABLED}`, `failed_login_count int default 0`, `locked_until` nullable, `activated_at` nullable), `admin_permissions` (PK `(user_id, permission)`, `permission ∈ {DISPUTE_RESOLVE, POLICY_MANAGE, ANALYTICS_VIEW, AUDIT_VIEW, RECONCILE}`), `payout_destinations` (`user_id` unique FK, `account_ref text unique`)
  - Result: Identity tables per data-model.md §2
  - Deps: T011 · Modules: users
  - AC: Case-insensitive uniqueness; FKs `ON DELETE RESTRICT`
  - Tests: `backend/tests/integration/test_users_constraints.py`
  - Impl note: Also add the deferred FK notifications.recipient_id → users.id (see T018).

- [X] T025 [US1] Create auth models in `backend/app/modules/auth/models.py` + migration: `mfa_methods` (`user_id` unique FK, `type = 'TOTP'`, `secret_encrypted bytea`, `status ∈ {PENDING, ACTIVE}`, `enrollment_token_hash` unique when not null, `enrollment_expires_at`, `last_used_step bigint`, `confirmed_at`), `login_challenges` (`token_hash` unique, `expires_at`, `attempts int default 0`, `consumed_at`), `sessions` (`token_hash` unique, `csrf_token_hash`, `last_seen_at`, `expires_at`, `revoked_at`; index `(user_id) WHERE revoked_at IS NULL`)
  - Result: Auth persistence per data-model.md §2
  - Deps: T024 · Modules: auth
  - AC: No plaintext tokens or secrets stored
  - Tests: covered by T040–T042

- [X] T026 [P] [US1] Implement `backend/app/modules/auth/passwords.py`: Argon2id hash/verify/needs_rehash; policy `len(password) >= 8` and ≤ 128
  - Result: Password handling per FR-008
  - Deps: T014 · Modules: auth
  - AC: Short password → `ValidationFailed`
  - Tests: `backend/tests/unit/test_passwords.py`

- [X] T027 [P] [US1] Implement `backend/app/modules/auth/mfa.py`: generate base32 secret, encrypt with Fernet, `otpauth://` URI (issuer "EPS (simulated)"), QR SVG via segno, `verify(secret, code, last_used_step)` with 30 s step, 6 digits, ±1 window, rejecting `step <= last_used_step`
  - Result: TOTP per research.md R7 / FR-002
  - Deps: T014 · Modules: auth
  - AC: Replay of same code rejected; expired code rejected
  - Tests: `backend/tests/unit/test_mfa.py`

- [X] T028 [US1] Implement `backend/app/modules/users/repository.py` and `service.py`: create pending user, `activate(user)` that in the same transaction sets `ACTIVE`, `activated_at`, and creates `payout_destinations.account_ref = 'SIM-BANK-' + 12 random digits` (retry on unique collision); `get_by_login` (case-insensitive); `has_permission(user, perm)`; `is_admin(user)`
  - Result: Account lifecycle incl. FR-007 destination generation
  - Deps: T024 · Modules: users
  - AC: Destination never updated after creation
  - Tests: `backend/tests/integration/test_users_service.py`

- [X] T029 [US1] Implement U1 in `backend/app/modules/auth/service.py`: `register_start` (validate, reject duplicate identifier with `Conflict("IDENTIFIER_UNAVAILABLE")`, ignore/deny any role fields, create user `PENDING_MFA_ENROLLMENT` + `mfa_methods PENDING` + enrollment token 15 min, audit `ACCOUNT_REGISTERED`) and `register_verify` (valid token + TOTP → mfa `ACTIVE`, `users.activate`, audit `MFA_ENROLLED`; invalid/expired → stays inactive, restartable)
  - Result: Ordinary-account registration with MFA
  - Deps: T026, T027, T028, T016 · Modules: auth, users, audit
  - AC: U1-AC1…AC7; no session created
  - Tests: T040
  - Impl note: Restart rule implemented: an identifier whose PENDING registration has an expired enrollment may register again (U1-AC6); any other existing account → 409 IDENTIFIER_UNAVAILABLE.

- [X] T030 [US1] Implement U2 in `backend/app/modules/auth/service.py`: `login_password` (generic `INVALID_CREDENTIALS`; inactive/disabled treated as invalid; locked → `Locked("ACCOUNT_LOCKED")`; issue `login_challenges` 5 min) and `login_mfa` (≤ 5 attempts per challenge, TOTP verify, update `last_used_step`, create session with token + CSRF token, reset `failed_login_count`); password or MFA failure increments counter, 5 consecutive → `locked_until = now + 15 min` + audit `ACCOUNT_LOCKED`; audit `LOGIN_SUCCEEDED`/`LOGIN_FAILED` without secrets
  - Result: Two-step MFA login with lockout
  - Deps: T029, T025 · Modules: auth, audit
  - AC: U2-AC1…AC4, FR-008
  - Tests: T041
  - Impl note: Failure counters/audit are committed before the error is raised; the 5th consecutive failure itself returns 423 ACCOUNT_LOCKED.

- [X] T031 [US1] Implement sessions in `backend/app/modules/auth/service.py`: `resolve_session(token)` enforcing 30 min idle and 8 h absolute expiry (from settings) and updating `last_seen_at`; `logout(token)` sets `revoked_at` (idempotent; missing/expired → same result), audit `LOGOUT`
  - Result: Server-side session lifecycle (FR-003)
  - Deps: T030 · Modules: auth
  - AC: U3-AC1…AC3; revoked token unusable
  - Tests: T041

- [X] T032 [US1] Implement `backend/app/modules/auth/deps.py`: `current_human` (cookie `eps_session`; for POST/PUT/PATCH/DELETE require `X-CSRF-Token` equal to session CSRF token), `require_role(USER|ADMIN)`, `require_permission(perm)` (ADMIN + permission, denial audited `ACCESS_DENIED`), `require_participant_user` (rejects ADMIN on participant endpoints with `Forbidden("ADMIN_NOT_PARTICIPANT")`) and `HumanPrincipal` in `backend/app/core/principals.py`
  - Result: Reusable authN/authZ dependencies (ACT-5, ACT-6, FR-075)
  - Deps: T031 · Modules: auth, core
  - AC: Missing CSRF → 403; non-Admin → 403 on admin deps
  - Tests: T044

- [X] T033 [US1] Implement `backend/app/core/authorization.py`: `assert_escrow_visible(escrow, principal)` (Buyer/Seller for humans, owning client for Merchant; otherwise records audit `ACCESS_DENIED` with actor, escrow id and operation — no escrow details — then raises `NotFound`; spec FR-081, analysis M2), `party_role(escrow, user) → BUYER|SELLER|None`
  - Result: Single resource-ownership check used by all escrow-scoped services
  - Deps: T032 · Modules: core
  - AC: Non-participant gets 404 (no existence leak) and an `ACCESS_DENIED` audit row exists
  - Tests: `backend/tests/integration/test_authorization_helpers.py`

- [X] T034 [US1] Implement auth router `backend/app/modules/auth/router.py` + `schemas.py` (`RegisterRequest`, `EnrollmentStarted`, `EnrollmentVerifyRequest`, `LoginRequest`, `LoginChallenge`, `LoginMfaRequest`, `Me` with `extra="forbid"`): `POST /auth/register`, `POST /auth/register/verify-mfa`, `POST /auth/login`, `POST /auth/login/mfa` (sets `eps_session` HttpOnly SameSite=Lax Secure-per-setting and readable `eps_csrf`), `POST /auth/logout` (clears cookies, 204), `GET /auth/me`
  - Result: U1–U3 HTTP endpoints matching contracts/openapi.yaml
  - Deps: T029–T032 · Modules: auth
  - AC: Schemas/status codes as in openapi.yaml `auth` tag
  - Tests: T040, T041

- [X] T035 [US1] Implement `backend/app/modules/notifications/router.py`: `GET /notifications?unread_only=` and `POST /notifications/{id}/read` (204, idempotent), `current_human` required, own notifications only (others → 404); mount in `backend/app/main.py`
  - Result: In-app notifications HTTP surface (analysis M5)
  - Deps: T018, T032 · Modules: notifications
  - AC: openapi.yaml `notifications` operations; other users' notifications → 404
  - Tests: `backend/tests/api/test_notifications.py`

- [X] T036 [US1] Implement `backend/app/cli.py seed-admin --login --name`: creates ADMIN `ACTIVE` user with random password printed once (or `--password`), ACTIVE TOTP method, all five permissions; prints TOTP secret + otpauth URI once; idempotent refusal if login exists; audit `SYSTEM` actor. Also `reset-mfa --login`: sets the account to `PENDING_MFA_ENROLLMENT` (ordinary) or re-issues a printed secret (Admin), revokes all sessions, audited `MFA_RESET` (spec FR-002, analysis L3)
  - Result: Admin pre-provisioning (ACT-2, FR-002) and operator MFA reset
  - Deps: T028, T027 · Modules: cli, users, auth
  - AC: Admin can complete U2 with printed secret; no payout destination for Admin; after `reset-mfa` old TOTP codes and sessions no longer work
  - Tests: `backend/tests/integration/test_cli_seed_admin.py`, `backend/tests/integration/test_cli_reset_mfa.py`
  - Impl note: Adds audit events ADMIN_PROVISIONED, MERCHANT_PROVISIONED, MFA_RESET — add them to the data-model event catalogue in docs (T161).

- [X] T037 [US8] Create merchant model `backend/app/modules/merchant/models.py` + migration: `merchant_clients` (`client_id` unique, `secret_hash`, `name`, `bound_seller_id` FK users NOT NULL, `status ∈ {ACTIVE, DISABLED}`)
  - Result: Merchant client persistence per data-model.md §2
  - Deps: T024 · Modules: merchant
  - AC: No plaintext secret column
  - Tests: covered by T043

- [X] T038 [US8] Implement `backend/app/modules/merchant/deps.py`: HTTP Basic `current_merchant` (Argon2id verify, `ACTIVE` only, generic 401 with `WWW-Authenticate: Basic`), `MerchantPrincipal`; add `merchantBasic` security scheme to OpenAPI
  - Result: Separate Merchant authentication (FR-005)
  - Deps: T037, T014 · Modules: merchant
  - AC: Merchant credentials sent to `/auth/login` fail (no matching user); session cookie not accepted on merchant routes
  - Tests: T043

- [X] T039 [US8] Implement `backend/app/cli.py seed-merchant --name --seller-login`: requires bound Seller to be an ACTIVE non-Admin user; generates `client_id` + 32-byte base64url secret printed once; stores Argon2id hash
  - Result: Merchant pre-provisioning (ACT-3, AS-2)
  - Deps: T037, T028 · Modules: cli, merchant
  - AC: Rejects Admin or inactive Seller
  - Tests: `backend/tests/integration/test_cli_seed_merchant.py`

- [X] T040 [US1] Write `backend/tests/api/test_auth_register.py` covering U1-AC1…AC7 (incl. privilege fields rejected, duplicate identifier, invalid/expired MFA, concurrent same-identifier registration → one account) and payout destination format `^SIM-BANK-\d{12}$`
  - Result: U1 verified
  - Deps: T034 · Modules: tests
  - AC: All U1 criteria pass
  - Tests: itself

- [X] T041 [US1] Write `backend/tests/api/test_auth_login_logout.py` covering U2-AC1…AC4, U3-AC1…AC3, lockout after 5 failures (password and MFA) and unlock after 15 min (clock advance), idle/absolute session expiry, CSRF required on logout
  - Result: U2/U3 and FR-008 verified
  - Deps: T034 · Modules: tests
  - AC: All criteria pass
  - Tests: itself

- [X] T042 [P] [US1] Write `backend/tests/integration/test_admin_seed_login.py`: seeded Admin logs in with TOTP, receives all permissions in `GET /auth/me`
  - Result: Admin provisioning verified end to end
  - Deps: T036, T034 · Modules: tests
  - AC: ACT-2, ACT-5
  - Tests: itself

- [X] T043 [P] [US8] Write `backend/tests/api/test_merchant_auth.py`: valid/invalid/missing Basic creds, disabled client → 401, Merchant creds on human login → 401, session cookie on merchant route → 401 (use a temporary probe route registered only in tests)
  - Result: Merchant authN isolation verified
  - Deps: T038, T039 · Modules: tests
  - AC: FR-005, U2-AC4
  - Tests: itself

- [X] T044 [P] Write `backend/tests/unit/test_authorization_deps.py`: `require_permission` per permission (Admin lacking it → 403 + `ACCESS_DENIED` audit), USER on admin dep → 403, ADMIN on participant dep → 403, missing CSRF → 403
  - Result: RBAC dependencies verified
  - Deps: T032, T033 · Modules: tests
  - AC: FR-075, ACT-6
  - Tests: itself

**Checkpoint**: Users can register, enroll MFA, log in, log out; Admin and Merchant can be seeded.

---

## Phase 3: Escrow Management

**Purpose**: Escrow aggregate, state machine, policy snapshot, B1, S1, B2, U4.

- [X] T045 [US2] Create policy models `backend/app/modules/policy/models.py` + migration: `policy_versions` (`version int unique`, `goods_evidence_required bool NOT NULL`, `services_evidence_required bool NOT NULL`, `change_reason text NOT NULL`, `created_by` FK nullable) with data insert **version 1: GOODS = false, SERVICES = true, reason "Initial policy (report SD S2 defaults)"**; `policy_snapshots` (`escrow_id` FK unique, `policy_version_id` FK, copied flags, `captured_at`)
  - Result: Policy persistence per data-model.md §3
  - Deps: T011 · Modules: policy
  - AC: A2-AC5 defaults present after migration
  - Tests: T061
  - Impl note: Implemented together with T047 in migration 0005_escrow_policy (snapshots reference escrows). policy_versions and policy_snapshots are immutable by trigger. The deferred audit/notification → escrows FKs were added in the same migration.

- [X] T046 [US2] Implement `backend/app/modules/policy/service.py`: `current()`, `capture_snapshot(session, escrow)` (copy current version + both flags), `evidence_required(snapshot, transaction_type)`
  - Result: Snapshot capture used by B1 and S2 (AS-16)
  - Deps: T045 · Modules: policy
  - AC: Snapshot never updated
  - Tests: T061
  - Impl note: Also add the deferred FKs audit_logs.escrow_id and notifications.escrow_id → escrows.id (see T016, T018).
  - Impl note: Update tests/integration/test_authorization_helpers.py to use real escrows once audit_logs.escrow_id gets its FK.

- [X] T047 [US2] Create escrow models `backend/app/modules/escrow/models.py` + migration: `escrows` (columns per data-model.md §4 incl. `amount_vnd bigint CHECK (amount_vnd > 0)`, `currency char(3) CHECK (currency = 'VND')`, `state` CHECK in 10 states, `seller_destination_ref NOT NULL`, `funding_provider`, `funding_source_ref`, `state_version int`), constraints `CHECK (buyer_id <> seller_id)`, `CHECK ((created_via = 'MERCHANT') = (merchant_client_id IS NOT NULL))`, `CHECK (state NOT IN ('HELD','DELIVERED','RELEASE_PENDING','REFUND_PENDING','RELEASED','REFUNDED') OR (funding_provider IS NOT NULL AND funding_source_ref IS NOT NULL))`, `CHECK (state <> 'CANCELLED' OR cancel_reason IS NOT NULL)`, indexes per data-model; `escrow_terms` (`escrow_id` PK/FK, `deliverable_description NOT NULL`, `acceptance_criteria NOT NULL`, `locked_at`) with trigger rejecting changes to the text columns and allowing `locked_at` only NULL → value
  - Result: Escrow tables with integrity constraints
  - Deps: T024, T037, T045 · Modules: escrow
  - AC: Each CHECK rejects a violating insert
  - Tests: `backend/tests/integration/test_escrow_constraints.py`

- [X] T048 [US2] Implement `backend/app/modules/escrow/state_machine.py`: transition table as data `{(from_state, trigger): to_state}` exactly matching spec §3.2 T1–T15 (triggers `B1, S1_ACCEPT, S1_REJECT, B2, B3, P1_SUCCEEDED, P1_FAILED, S2, B4, U8_ACCEPT, A1_RELEASE, A1_REFUND, P2_SUCCEEDED, P3_SUCCEEDED`), `apply(session, escrow, trigger, actor, reason=None)` that validates, sets `state`, increments `state_version`, sets `held_at/delivered_at/closed_at`, writes audit (`previous_state`, `new_state`, `reason`), raises `Conflict("INVALID_STATE")` otherwise; terminal states have no outgoing transitions; also export `is_payout_reserved(escrow)` ≡ `state IN ('RELEASE_PENDING','REFUND_PENDING')` (spec §3.2 "Reserved payout"), the only predicate guards may use for "reserved payout"
  - Result: Sole writer of `escrows.state` (constitution II)
  - Deps: T047, T016 · Modules: escrow
  - AC: Spec §3.2 invalid-transition list all raise
  - Tests: T049
  - Impl note: B3 records audit event FUNDING_REQUESTED (escrow transition); the payments module will record FUNDING_ATTEMPT_CREATED separately — add FUNDING_REQUESTED to the docs event catalogue (T161).

- [X] T049 [P] [US2] Write `backend/tests/unit/test_state_machine.py`: parametrize all 10 states × 14 triggers; assert allowed pairs map to the spec target and every other pair raises; terminal states reject everything; table equals a fixture copied from spec §3.2
  - Result: Exhaustive transition coverage (SC-002)
  - Deps: T048 · Modules: tests
  - AC: 140 cases pass
  - Tests: itself

- [X] T050 [US2] Implement `backend/app/modules/escrow/repository.py`: `get(id)`, `get_for_update(id)` (via `lock_row`), `get_by_reference`, `list_for_party(user_id, role, state, cursor, limit)` (keyset pagination on `(created_at, id)`), `insert`, reference generator `ESC-YYYYMMDD-XXXXXX` (unique retry)
  - Result: Escrow data access incl. locking
  - Deps: T047, T015 · Modules: escrow
  - AC: Pagination stable; lock honored
  - Tests: `backend/tests/integration/test_escrow_repository.py`

- [X] T051 [US2] Implement B1 `create_escrow(session, creator, data, merchant_client=None)` in `backend/app/modules/escrow/service.py`: resolve Seller by login (unknown/inactive → `ValidationFailed("UNKNOWN_SELLER")`), reject Buyer = Seller (`SELF_TRADE`) and Admin party (`ADMIN_PARTY`), validate amount integer > 0 and text lengths ≤ 4000, copy Seller `payout_destinations.account_ref` to `seller_destination_ref`, insert escrow + terms, `policy.capture_snapshot`, apply `B1` (→ `AWAITING_SELLER`), notify Seller `ESCROW_CREATED`, audit `ESCROW_CREATED`
  - Result: B1 business logic reusable by B1.API
  - Deps: T048, T050, T046, T018, T028 · Modules: escrow, policy, users, notifications, audit
  - AC: B1-AC1…AC4, AC7; FR-011
  - Tests: T057

- [X] T052 [US2] Implement S1 `respond_to_terms(session, user, escrow_id, decision, reason)` in `backend/app/modules/escrow/service.py`: lock escrow, assert caller is Seller (else 404), state must be `AWAITING_SELLER`; ACCEPT → set `escrow_terms.locked_at`, apply `S1_ACCEPT`, audit `TERMS_ACCEPTED`; REJECT requires reason → apply `S1_REJECT` with `cancel_reason`, `cancelled_by = SELLER`, audit `ESCROW_CANCELLED` (`SELLER_REJECTED`); notify Buyer
  - Result: S1 with stale/opposite response rejection
  - Deps: T051 · Modules: escrow
  - AC: S1-AC1…AC6
  - Tests: T058
  - Impl note: Buyer calling S1 → 403 NOT_SELLER; non-participants → 404 + ACCESS_DENIED audit.

- [X] T053 [US2] Implement B2 `cancel(session, user, escrow_id, reason)` in `backend/app/modules/escrow/service.py`: lock escrow; Buyer only; allowed only in `AWAITING_SELLER`/`AWAITING_FUNDING` (state-based guard is sufficient because an active or successful funding attempt implies `FUNDING_PENDING` or later — document this invariant in code); already `CANCELLED` → return 200 with the cancelled escrow for any Buyer cancel request (regardless of idempotency key; no new audit row — spec B2-AC3, analysis M1); else `Conflict("INVALID_STATE")`/`FUNDING_UNRESOLVED` for `FUNDING_PENDING`
  - Result: B2 safe cancellation
  - Deps: T051 · Modules: escrow
  - AC: B2-AC1…AC5 (AC2/AC4 re-verified in T085 and T154)
  - Tests: T059
  - Impl note: Seller calling B2 → 403 NOT_BUYER; FUNDING_PENDING → 409 FUNDING_UNRESOLVED; other states → 409 INVALID_STATE.

- [X] T054 [US4] Implement `backend/app/modules/escrow/actions.py`: `allowed_actions(escrow, principal_role, ctx)` where `ctx` = {active_attempt, pending_proposal (with proposer), open_dispute, delivery, evidence_ok}; initial rules for ACCEPT_TERMS, REJECT_TERMS, CANCEL, FUND; extension points for later phases (RECORD_DELIVERY, CONFIRM_RELEASE, PROPOSE_REFUND, WITHDRAW_REFUND, RESPOND_REFUND, OPEN_DISPUTE, SUBMIT_EVIDENCE)
  - Result: Server-computed actions for the UI (constitution II/VII)
  - Deps: T048 · Modules: escrow
  - AC: Actions mirror service guards (shared predicate functions, not duplicated logic)
  - Tests: `backend/tests/unit/test_allowed_actions.py` (extended in T100, T113)

- [X] T055 [US4] Implement U4 `list_escrows` and `get_escrow_detail` in `backend/app/modules/escrow/service.py`: participant-only via `assert_escrow_visible`; detail DTO with terms, policy snapshot (version + `evidence_required` for its type), `payment_status`, `delivery`, `refund_proposal`, `dispute`, `allowed_actions`, `simulated: true`; providers for payment/delivery/proposal/dispute sections are injected by later phases (return `None` until then); database read failures (`OperationalError`) map to `Unavailable` → 503 problem+json with no status data (U4-AC5, analysis M3)
  - Result: U4 read model
  - Deps: T054, T033 · Modules: escrow
  - AC: U4-AC1, AC3, AC4, AC5, AC6
  - Tests: T060

- [X] T056 [US2] Implement `backend/app/modules/escrow/schemas.py` (`CreateEscrowRequest`, `SellerResponseRequest`, `ReasonRequest`, `EscrowSummary`, `EscrowSummaryPage`, `EscrowDetail` per openapi.yaml, `extra="forbid"`) and `router.py`: `GET /escrows`, `POST /escrows` (201, idempotency scope `escrow.create`), `GET /escrows/{id}`, `POST /escrows/{id}/seller-response` (`escrow.seller_response`), `POST /escrows/{id}/cancel` (`escrow.cancel`); all `require_participant_user`
  - Result: B1, S1, B2, U4 HTTP endpoints
  - Deps: T051–T055, T017 · Modules: escrow
  - AC: openapi.yaml `escrows` operations for these paths
  - Tests: T057–T060

- [X] T057 [US2] Write `backend/tests/api/test_escrow_create.py`: B1-AC1…AC7 (incl. amount 0, `1.5`, negative, missing criteria, self-trade, Admin as Seller, unknown Seller, same key same body → same escrow, same key different body → 409, funding unavailable before S1 via `allowed_actions`)
  - Result: B1 verified
  - Deps: T056 · Modules: tests
  - AC: All pass
  - Tests: itself
  - Impl note: tests/factories.make_escrow/force_state provide test-only state preconditions for later phases (bypass state machine only in tests).

- [X] T058 [P] [US2] Write `backend/tests/api/test_seller_response.py`: S1-AC1…AC6 (non-Seller → 404, Buyer-cancelled → 409, repeat identical → replay, opposite after recorded → 409, terms immutable trigger)
  - Result: S1 verified
  - Deps: T056 · Modules: tests
  - AC: All pass
  - Tests: itself

- [X] T059 [P] [US2] Write `backend/tests/api/test_cancel.py`: B2-AC1, AC3, AC5 (Seller/non-participant rejected; repeat with a **different** idempotency key returns the same cancelled result; reason required)
  - Result: B2 base cases verified
  - Deps: T056 · Modules: tests
  - AC: All pass
  - Tests: itself

- [X] T060 [P] [US4] Write `backend/tests/api/test_escrow_view.py`: U4-AC1, AC3, AC4, AC5, AC6 (list filtered by role/state, other user's id → 404, empty list, forced read failure → 503 with no escrow data, GET does not change `updated_at`/`state_version`)
  - Result: U4 verified (AC2 in T079)
  - Deps: T056 · Modules: tests
  - AC: All pass
  - Tests: itself

- [X] T061 [P] [US2] Write `backend/tests/integration/test_policy_snapshot.py`: snapshot captured at B1 equals current version; publishing a new version (direct insert) does not change existing snapshots
  - Result: AS-16, S2-AC3 groundwork verified
  - Deps: T051 · Modules: tests
  - AC: Pass
  - Tests: itself

**Checkpoint**: Escrows can be created, accepted/rejected, cancelled and viewed; state machine proven.

---

## Phase 4: Payment Integration

**Purpose**: Mock Bank/Gateway, adapters, attempts, centralized confirmation (P1–P3),
funding (B3), payout reservation for release/refund, unknown-result handling, callbacks.
**Highest-risk phase — complete with tests before Phase 5.**

### 4a. Mock providers service

- [X] T062 [P] [US2] Implement `backend/mock_providers/db.py` and `models.py` (database `eps_mock`, `create_all` at startup): `voided_references` (`provider`, `eps_reference`, PK both), `instructions` (`id`, `provider ∈ {BANK, GATEWAY}`, `eps_reference` unique per provider, `provider_ref` unique, `kind`, `amount_vnd`, `currency`, `counterparty_ref`, `callback_url`, `status ∈ {PENDING, SUCCEEDED, FAILED}`, `source_ref`, `held_callback jsonb`, `last_message_id`), `provider_settings` (`provider` PK, `dispatch_mode ∈ {NORMAL, TIMEOUT}`), `sent_callbacks` log
  - Result: Mock provider state isolated from EPS
  - Deps: T013 · Modules: mock_providers
  - AC: No import of `app.*` from `mock_providers` (architecture test)
  - Tests: T066
  - Impl note: Added mock_providers/config.py (MockSettings), a dedicated eps_mock_test database for tests (init SQL updated) and a git-ignored root mock_providers.env sharing the HMAC secrets with backend/.env.

- [X] T063 [US2] Implement `backend/mock_providers/provider_router.py`: `POST /{provider}/instructions` (idempotent on `eps_reference` → same `provider_ref`; Gateway rejects `RELEASE` with 422; in `TIMEOUT` mode store then sleep `TIMEOUT_MODE_DELAY_SECONDS` before replying), `GET /{provider}/instructions/{eps_reference}` (signed `ProviderResult` body or signed 404 `NOT_FOUND`; answering `NOT_FOUND` inserts a tombstone row `voided_references(provider, eps_reference)` so any later `POST …/instructions` with that reference returns `409 REFERENCE_VOIDED` and is never executed — spec FR-032); Bank FUNDING success `source_ref = counterparty_ref`, Gateway `source_ref = 'SIM-GW-TOK-' + 16 hex` stable per instruction
  - Result: Provider API per contracts/payment-providers.md §3
  - Deps: T062, T014 · Modules: mock_providers
  - AC: Contract table rows for dispatch/query; voided reference can never be executed
  - Tests: T066
  - Impl note: On the EPS side every non-2xx dispatch reply (incl. 409 REFERENCE_VOIDED and 422) maps to UNKNOWN, never FAILED; only a signed result can finalize.

- [X] T064 [US2] Implement `backend/mock_providers/callback_sender.py`: build `ProviderResult`, sign `HMAC_SHA256(secret, timestamp + "." + body)`, POST to `callback_url` with `X-Provider-Message-Id/Timestamp/Signature`; support hold, deliver-held, resend (same id), resend-new-id, mismatch (amount + 1), contradiction (opposite final status), wrong-secret (test hook)
  - Result: Every callback scenario producible
  - Deps: T063 · Modules: mock_providers
  - AC: research.md R5 list complete
  - Tests: T066

- [X] T065 [US2] Implement `backend/mock_providers/control_router.py` and wire `backend/mock_providers/main.py`: `GET /control/instructions`, `PUT /control/providers/{provider}/dispatch-mode`, `POST /control/instructions/{id}/{succeed|fail|keep-pending|deliver-held|resend|resend-new-id|send-mismatch|send-contradiction}` (`succeed`/`fail` accept `?hold=true`)
  - Result: Tester control API (FR-031)
  - Deps: T064 · Modules: mock_providers
  - AC: Contract §3 control table implemented exactly; not reachable via EPS backend routes
  - Tests: T066

- [X] T066 [US2] Write `backend/tests/payments/test_mock_providers.py` (mock app via ASGITransport, callback target captured by a stub): idempotent dispatch, Gateway RELEASE rejected, status query signed + 404, each control action emits the expected signed callback (same/new message id, mismatch, contradiction, held then delivered), TIMEOUT mode delays reply, status query for unknown reference returns 404 and a later instruction with that reference returns 409 `REFERENCE_VOIDED`
  - Result: Simulator behaviour verified
  - Deps: T065 · Modules: tests
  - AC: All pass
  - Tests: itself

### 4b. EPS payments core

- [X] T067 [US2] Create payments models `backend/app/modules/payments/models.py` + migration: `payment_attempts` (columns per data-model.md §5), `provider_messages`, `reconciliation_flags`; constraints verbatim: `uq_attempt_active_per_escrow UNIQUE (escrow_id) WHERE status IN ('PENDING','UNKNOWN')`, `uq_funding_success_per_escrow UNIQUE (escrow_id) WHERE kind='FUNDING' AND status='SUCCEEDED'`, `uq_payout_success_per_escrow UNIQUE (escrow_id) WHERE kind IN ('RELEASE','REFUND') AND status='SUCCEEDED'`, `uq_provider_ref UNIQUE (provider, provider_ref) WHERE provider_ref IS NOT NULL`, `ck_release_via_bank CHECK (kind <> 'RELEASE' OR provider = 'BANK')`, `ck_retry_reason`, `ck_final_ts`; worklist index; `provider_messages` `UNIQUE (provider, provider_message_id) WHERE provider_message_id IS NOT NULL`; `reconciliation_flags` per data-model.md (provider_message_id unique when not null; `UNIQUE (provider, window_start) WHERE reason = 'UNAUTHENTICATED'`; `occurrence_count`, `last_seen_at`); trigger rejecting UPDATE of attempts whose status is `SUCCEEDED`/`FAILED`; map constraint names to problem codes in T012's handler
  - Result: Payment persistence with integrity backstops
  - Deps: T047 · Modules: payments
  - AC: Each constraint rejects a violating insert; final-attempt update raises
  - Tests: T084

- [X] T068 [US2] Implement `backend/app/modules/payments/providers/base.py` (`ProviderKind`, `PaymentInstruction`, `DispatchOutcome`, `VerifiedProviderResult`, `QueryUnavailable`, `PaymentProviderPort` exactly as contracts/payment-providers.md §2) and `providers/signing.py` (sign/verify, 300 s timestamp window)
  - Result: Provider port and signature rules
  - Deps: T014 · Modules: payments.providers
  - AC: Port has no DB dependency
  - Tests: `backend/tests/unit/test_provider_signing.py`

- [X] T069 [P] [US2] Implement `backend/app/modules/payments/providers/bank.py` `BankAdapter` (kinds FUNDING, RELEASE, REFUND): `dispatch` via httpx with `PROVIDER_DISPATCH_TIMEOUT_SECONDS`; timeout/connection error/5xx/malformed → `DispatchOutcome(status="UNKNOWN")`; `query_status` → `VerifiedProviderResult` (404 → `NOT_FOUND`) or `QueryUnavailable`; `verify_callback`
  - Result: Bank adapter
  - Deps: T068 · Modules: payments.providers
  - AC: Timeout never maps to FAILED (FR-026)
  - Tests: T082

- [X] T070 [P] [US2] Implement `backend/app/modules/payments/providers/gateway.py` `GatewayAdapter` (kinds FUNDING, REFUND only; RELEASE raises before any HTTP call), same error mapping as Bank
  - Result: Gateway adapter
  - Deps: T068 · Modules: payments.providers
  - AC: FR-022
  - Tests: T082

- [X] T071 [P] [US2] Implement `backend/app/modules/payments/providers/fake.py` `FakeProviderAdapter` (in-memory, scripted outcomes: accept, unknown, raise) and register a pytest fixture in `backend/tests/conftest.py`
  - Result: Deterministic adapter for service tests
  - Deps: T068 · Modules: payments.providers, tests
  - AC: Implements the same port
  - Tests: used by T081

- [X] T072 [US2] Implement `backend/app/modules/payments/repository.py` and `service.py`: adapter registry by provider; `create_attempt(session, escrow, kind, provider, counterparty_ref, trigger, actor, reason=None, retry_of=None)` (reference `PAY-…`, status PENDING, audit `FUNDING_ATTEMPT_CREATED`/`PAYOUT_RESERVED`) inside the caller's transaction; `dispatch_after_commit(attempt_id)` → adapter.dispatch → new transaction: lock escrow then attempt; if the attempt is still non-final (PENDING or UNKNOWN — the sweeper may have set UNKNOWN first) record `provider_ref`+`dispatched_at` when the dispatch was accepted (audit `ATTEMPT_DISPATCHED`, status unchanged if UNKNOWN), or set UNKNOWN on dispatch failure (audit `ATTEMPT_UNKNOWN`) (analysis L9); never overwrite a final status set by an early callback; FastAPI `BackgroundTasks`-free: called synchronously after commit by the router helper `run_after_commit`
  - Result: Two-phase dispatch (research.md R6)
  - Deps: T067, T069, T070 · Modules: payments
  - AC: Callback arriving before Tx2 is not overwritten; dispatch outside DB transaction
  - Tests: T081, T082
  - Impl note: payments never imports the escrow module: it locks escrow rows with core.locking.lock_escrow_row. The funding route returns the stored (pre-dispatch) response so idempotent replays are byte-identical; dispatch runs only on the first execution.

- [X] T073 [US2] Implement `backend/app/modules/payments/confirmation.py` `PaymentConfirmationService.apply(result)` exactly per data-model.md §8.3: **signature checked first** — unauthenticated → record message with `provider_message_id = NULL` (raw header kept in `raw_payload`), `UNAUTHENTICATED` + upsert the hourly grouped flag (increment `occurrence_count`; analysis L6); only authenticated messages are deduplicated on message id → `DUPLICATE` (analysis H1); unknown reference → `UNKNOWN_ATTEMPT` + flag; lock escrow then attempt; final attempt + same status → `DUPLICATE`, different → `CONTRADICTION` + flag; reported PENDING → `NON_FINAL`; match kind, amount, currency, counterparty/source, provider → `MISMATCH` + flag; SUCCEEDED → attempt SUCCEEDED + escrow `P1_SUCCEEDED` (set `funding_provider`, `funding_source_ref` from `source_ref`) / `P2_SUCCEEDED` / `P3_SUCCEEDED` + close OPEN flags for the attempt; `NOT_FOUND` (status query only) → treated as FAILED only if `now − attempt.created_at > PROVIDER_DISPATCH_TIMEOUT_SECONDS + PROVIDER_NOT_FOUND_GRACE_SECONDS`, otherwise `NON_FINAL` (spec FR-032); FAILED or accepted NOT_FOUND → attempt FAILED + (FUNDING: escrow `P1_FAILED`; payouts: escrow unchanged, audit `PAYOUT_FAILED`); notifications; single transaction
  - Result: Only code that finalizes attempts (constitution III)
  - Deps: T072, T048 · Modules: payments, escrow, audit, notifications
  - AC: Every row of contracts/payment-providers.md §4 matrix
  - Tests: T081
  - Impl note: Escrow changes go through escrow.service hooks (record_funding_confirmed/failed, record_payout_confirmed). A matched final result for an escrow not in the matching *_PENDING state is treated as CONTRADICTION. Signature freshness uses wall-clock time (transport), business ages use the injectable clock.

- [X] T074 [US2] Implement `backend/app/modules/payments/callbacks_router.py`: `POST /provider-callbacks/{bank|gateway}` reading raw body, verifying signature via adapter, calling `apply`, returning `ProviderAck {received, outcome}`; bad signature → recorded then 401
  - Result: P1–P3 callback entry point
  - Deps: T073 · Modules: payments
  - AC: openapi.yaml `providerCallback`
  - Tests: T082

- [X] T075 [US2] Implement result-wait sweeper `backend/app/modules/payments/sweeper.py` started from the FastAPI lifespan in `backend/app/main.py` (every `RESULT_SWEEPER_INTERVAL_SECONDS`, default 15): select `PENDING` attempts with `created_at < now − PROVIDER_RESULT_WAIT_SECONDS` (default 120); for each, new transaction: lock escrow then attempt, if still `PENDING` set `UNKNOWN`, audit `ATTEMPT_UNKNOWN` (actor `SYSTEM`); never touches final attempts or escrow state; disabled in tests unless invoked explicitly (`run_once()`)
  - Result: Accepted-but-never-answered attempts surface as UNKNOWN (spec FR-026, AS-6; analysis H2)
  - Deps: T072 · Modules: payments, main
  - AC: P1-AC3; sweeper racing a callback never overwrites a final result
  - Tests: T081 (sweeper cases), T154 (sweeper ∥ callback)
  - Impl note: RESULT_SWEEPER_ENABLED setting added (false in tests; run_once is called explicitly).

- [X] T076 [US2] Implement B3 `fund(session, user, escrow_id, provider, terms_confirmed)` in `backend/app/modules/escrow/service.py` + route `POST /escrows/{id}/funding` (idempotency scope `escrow.fund`, 202): lock escrow; Buyer only; state `AWAITING_FUNDING`; `terms_confirmed` must be true; Bank funding `counterparty_ref` = Buyer payout destination, Gateway null; `payments.create_attempt(FUNDING)`; apply `B3`; commit; `dispatch_after_commit`; response reflects state after dispatch
  - Result: B3 never sets HELD itself
  - Deps: T073, T056 · Modules: escrow, payments
  - AC: B3-AC1…AC6
  - Tests: T083

- [X] T077 [US3] Implement `payments.service.reserve_release(session, escrow, trigger ∈ {B4, A1}, actor, reason)`: requires escrow locked by caller; creates RELEASE attempt with provider BANK and `counterparty_ref = escrow.seller_destination_ref`; caller applies the escrow transition in the same transaction
  - Result: Single release-reservation path (FR-022, FR-024, FR-025)
  - Deps: T072 · Modules: payments
  - AC: Reservation committed before provider call
  - Tests: T086

- [X] T078 [US5] Implement `payments.service.reserve_refund(session, escrow, trigger ∈ {U8, A1}, actor, reason)`: REFUND attempt with provider = `escrow.funding_provider`, `counterparty_ref = escrow.funding_source_ref`
  - Result: Refund always to original provider/source (FR-023, AS-13)
  - Deps: T072 · Modules: payments
  - AC: No parameter allows another destination
  - Tests: T086

- [X] T079 [US4] Extend U4 detail in `backend/app/modules/escrow/service.py` with `payment_status` (`current_attempt` = latest attempt, `is_pending` = status ∈ {PENDING, UNKNOWN}) via `payments.service.summary_for_escrow`; UI-facing label never "paid" for non-final
  - Result: Pending operations visible with query reference
  - Deps: T073, T055 · Modules: escrow, payments
  - AC: U4-AC2
  - Tests: T083 (assertions on detail payload)

- [X] T080 [US2] Add `allowed_actions` FUND/CANCEL rules for `FUNDING_PENDING` (none) and after confirmed failure (FUND, CANCEL) in `backend/app/modules/escrow/actions.py`
  - Result: UI hides cancel/fund while unresolved
  - Deps: T054, T073 · Modules: escrow
  - AC: B2-AC2, P1-AC3
  - Tests: `backend/tests/unit/test_allowed_actions.py`

### 4c. Payment tests

- [X] T081 [US2] Write `backend/tests/payments/test_confirmation_matrix.py` (FakeProviderAdapter, direct `apply` calls): P1-AC1…AC9 and payout equivalents — success, confirmed failure, PENDING non-final, UNKNOWN then late success, duplicate same id, duplicate new id, mismatch (amount/currency/source/provider), contradiction after FAILED and after CANCELLED, stale non-final after success, unauthenticated, unknown reference, **forged message reusing a future genuine message id (genuine one still applied)**, `NOT_FOUND` on a young attempt (unchanged) vs an attempt older than timeout + grace (FAILED), sweeper `run_once()` turning an old `PENDING` into `UNKNOWN` and ignoring final attempts; assert flags opened/closed, audit rows, escrow state and `funding_source_ref`
  - Result: Central confirmation proven
  - Deps: T073 · Modules: tests
  - AC: Every matrix row asserted
  - Tests: itself

- [X] T082 [US2] Write `backend/tests/payments/test_provider_integration.py` (real adapters → mock-providers app in-process via ASGITransport; mock callbacks routed to EPS TestClient): dispatch accepted, TIMEOUT mode → UNKNOWN, held then delivered callback → HELD once, resend/resend-new-id → DUPLICATE, mismatch → flag, wrong-secret ×3 → 401 each + one grouped flag with `occurrence_count = 3`, Gateway RELEASE refused before HTTP, status query `NOT_FOUND` then late original dispatch → `409 REFERENCE_VOIDED` and no money moves
  - Result: Adapter ↔ mock ↔ confirmation path proven over HTTP
  - Deps: T074, T066 · Modules: tests
  - AC: All pass
  - Tests: itself
  - Impl note: The live mock runs as a real uvicorn server in a background thread (real network timeouts); its callbacks are delivered to the EPS TestClient.

- [X] T083 [US2] Write `backend/tests/api/test_fund.py`: B3-AC1…AC6 (non-Buyer 404, wrong states 409, repeat key replay, `terms_confirmed=false` 422, detail shows pending with `PAY-` reference, client cannot set HELD)
  - Result: B3 verified
  - Deps: T076, T079 · Modules: tests
  - AC: All pass
  - Tests: itself

- [X] T084 [P] [US2] Write `backend/tests/integration/test_payment_constraints.py`: violate each payments constraint/trigger listed in T067 and assert IntegrityError → mapped 409 code
  - Result: DB backstops proven
  - Deps: T067 · Modules: tests
  - AC: All constraints covered
  - Tests: itself

- [X] T085 [P] [US2] Write `backend/tests/api/test_cancel_after_funding.py`: cancel rejected in `FUNDING_PENDING` (PENDING and UNKNOWN), allowed after confirmed funding FAILED; re-fund after FAILED creates a new attempt (either provider, AS-5)
  - Result: B2-AC2 and P1-AC2 follow-ups verified
  - Deps: T076 · Modules: tests
  - AC: Pass
  - Tests: itself

- [X] T086 [US3] Write `backend/tests/payments/test_release_refund_execution.py` (escrow factories in DELIVERED/HELD, call `reserve_release`/`reserve_refund` + transition + dispatch, then `apply`): P2-AC1…AC7, P3-AC1…AC4 — RELEASED/REFUNDED once, FAILED keeps `*_PENDING` locked, UNKNOWN keeps pending, refund goes to original provider/source for Bank- and Gateway-funded escrows, release never via Gateway
  - Result: P2/P3 proven before user-facing triggers exist
  - Deps: T077, T078, T073 · Modules: tests
  - AC: All pass
  - Tests: itself

- [X] T087 [US2] Write `backend/tests/payments/test_crash_recovery.py` (in-process mock providers): simulate a process stop after Tx1 commits and before dispatch (patch `dispatch_after_commit` to raise) for FUNDING and RELEASE; verify the attempt stays `PENDING`, the sweeper marks it `UNKNOWN`, replaying the original request returns the stored response without dispatching, A5 status query returns `NOT_FOUND` → attempt `FAILED` only after timeout + grace, the reference is voided at the mock, a payout retry creates one linked attempt, and a late delivery of the original instruction is rejected — final state has exactly one successful payout/funding
  - Result: Restart safety proven (spec FR-083, FR-032; analysis H4)
  - Deps: T086, T075, T063 · Modules: tests
  - AC: Zero duplicate transfers in every scenario
  - Tests: itself
  - Impl note: The payout retry is exercised through payments.reserve_release(retry_of=…, trigger="A5_RETRY") — the exact call the A5 service (T120) will make.

**Checkpoint**: Funding works end to end with the simulator; release/refund execution and every
provider outcome are proven at service level.

---

## Phase 5: Delivery and Refund

**Purpose**: Evidence files, S2, B4, U7, U8.

- [X] T088 [US3] Create evidence model `backend/app/modules/evidence/models.py` + migration: `evidence_files` (`delivery_id` uuid nullable — FK constraint added in the T092 migration, `dispute_evidence_id` uuid nullable — FK added in T107 migration, `original_filename`, `media_type`, `size_bytes CHECK (size_bytes > 0 AND size_bytes <= 10485760)`, `sha256 char(64)`, `storage_key`, `uploaded_by` FK), `CHECK (num_nonnulls(delivery_id, dispute_evidence_id) = 1)`, indexes on both FKs, immutability trigger
  - Result: Evidence metadata persistence
  - Deps: T047 · Modules: evidence
  - AC: data-model.md §4 evidence_files
  - Tests: `backend/tests/integration/test_evidence_constraints.py`
  - Impl note: evidence_files has an added immutable escrow_id FK (download access resolves the escrow without reading delivery/dispute tables). Migration 0007 creates deliveries, evidence_files (with the delivery FK — analysis H3) and refund_proposals together; media_type is also CHECK-constrained.

- [X] T089 [P] [US3] Implement `backend/app/modules/evidence/validation.py`: validate whole submission before storing — explanation required (1–4000 chars), file count ≤ `EVIDENCE_MAX_FILES` (5) → `TOO_MANY_FILES`, each file ≤ `EVIDENCE_MAX_FILE_MB` (10 MB) → 413, type by magic bytes via `filetype` ∈ PDF/PNG/JPEG, or plain text if valid UTF-8 without NUL → else `FILE_TYPE_NOT_ALLOWED`; sanitize filename
  - Result: FR-086/FR-087 enforcement
  - Deps: T009 · Modules: evidence
  - AC: Renamed `.exe` → `.pdf` rejected
  - Tests: T101

- [X] T090 [P] [US3] Implement `backend/app/modules/evidence/storage.py`: content-addressed write `sha256/ab/cd/<hash>` under `EVIDENCE_STORAGE_DIR` (write temp then atomic rename; dedupe), streaming read
  - Result: Immutable file storage
  - Deps: T009 · Modules: evidence
  - AC: Same content stored once
  - Tests: `backend/tests/unit/test_evidence_storage.py`

- [X] T091 [US3] Implement `backend/app/modules/evidence/service.py` (`store_submission(session, owner, files, uploader)` → rows + audit fields name/size/sha256 only) and `router.py` `GET /files/{id}`: allowed for escrow Buyer/Seller and Admin with `DISPUTE_RESOLVE` (spec FR-088); Merchant/others → 404; headers `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`
  - Result: FR-088 access control
  - Deps: T088–T090, T033 · Modules: evidence
  - AC: U6-AC7 groundwork
  - Tests: T106
  - Impl note: Admins without DISPUTE_RESOLVE get 404 plus an ACCESS_DENIED audit row (same path as other non-visible callers).

- [X] T092 [US3] Create delivery model `backend/app/modules/delivery/models.py` + migration: `deliveries` (`escrow_id` FK unique, `seller_id` FK, `description text NOT NULL`, `recorded_at`), immutable; the same migration adds FK `evidence_files.delivery_id → deliveries.id` (analysis H3)
  - Result: One delivery per escrow
  - Deps: T047, T088 · Modules: delivery, evidence
  - AC: Second delivery insert fails
  - Tests: T102

- [X] T093 [US3] Implement S2 `record_delivery(session, user, escrow_id, explanation, files)` in `backend/app/modules/delivery/service.py`: lock escrow; Seller only; state `HELD`; no PENDING proposal (`BLOCKED_BY_PROPOSAL`), no OPEN dispute (`BLOCKED_BY_DISPUTE`), not `is_payout_reserved`; captured snapshot requires ≥ 1 attachment if evidence required (`EVIDENCE_REQUIRED`), else ≥ 0; store delivery + files; apply `S2`; notify Buyer; audit `DELIVERY_RECORDED`; route `POST /escrows/{id}/delivery` multipart (idempotency scope `escrow.delivery`, key + hash over explanation and file hashes)
  - Result: S2 without any money movement
  - Deps: T091, T092, T048 · Modules: delivery, escrow, evidence
  - AC: S2-AC1…AC8, FR-014
  - Tests: T102
  - Impl note: Command in delivery/service.py (uses escrow.service lock/transition hooks); escrow read model uses delivery/queries.py and evidence/queries.py so imports stay one-directional. Upload validation is exposed via delivery.service.validate_upload.

- [X] T094 [US3] Implement B4 `confirm_release(session, user, escrow_id)` in `backend/app/modules/escrow/service.py` + route `POST /escrows/{id}/release` (scope `escrow.release`, 202): lock escrow; Buyer only; state `DELIVERED`; re-verify delivery satisfies captured policy (AS-10); no PENDING proposal, no OPEN dispute, not `is_payout_reserved` (`PAYOUT_RESERVED`); `reserve_release(B4)`; apply `B4`; audit `RELEASE_REQUESTED`; commit; dispatch
  - Result: B4 → P2
  - Deps: T093, T077 · Modules: escrow, payments
  - AC: B4-AC1…AC5, FR-015
  - Tests: T103

- [X] T095 [US5] Create refunds model `backend/app/modules/refunds/models.py` + migration: `refund_proposals` (`proposer_role ∈ {BUYER, SELLER}`, `reason NOT NULL`, `status ∈ {PENDING, WITHDRAWN, REJECTED, APPROVED, INVALIDATED}`, `responder_id`, `responded_at`, `withdrawn_at`, `invalidated_by_dispute_id` nullable — FK added in T107), `UNIQUE (escrow_id) WHERE status='PENDING'`, `UNIQUE (escrow_id) WHERE status='APPROVED'`, `CHECK (responder_id IS NULL OR responder_id <> proposer_id)`, trigger blocking updates of final rows; no amount column
  - Result: Proposal persistence; partial refunds impossible by construction
  - Deps: T047 · Modules: refunds
  - AC: data-model.md §6
  - Tests: T104

- [X] T096 [US5] Implement U7 propose in `backend/app/modules/refunds/service.py`: lock escrow; participant; state `HELD`/`DELIVERED`; no OPEN dispute, not `is_payout_reserved` (`PAYOUT_RESERVED`), no PENDING proposal (`PROPOSAL_PENDING`); create PENDING; notify counterpart; audit `REFUND_PROPOSED`
  - Result: U7 propose (FR-040, AS-14 re-proposal allowed)
  - Deps: T095 · Modules: refunds
  - AC: U7-AC1, AC2, AC6, AC7, AC8
  - Tests: T104

- [X] T097 [US5] Implement U7 withdraw in `backend/app/modules/refunds/service.py`: lock escrow then proposal; caller must be proposer (`NOT_PROPOSER` 403); status PENDING (`PROPOSAL_NOT_PENDING` 409); → WITHDRAWN; audit; delivery untouched
  - Result: U7 withdraw
  - Deps: T096 · Modules: refunds
  - AC: U7-AC3…AC5
  - Tests: T104

- [X] T098 [US5] Implement U8 respond in `backend/app/modules/refunds/service.py`: lock escrow then proposal; caller ≠ proposer (`SELF_APPROVAL` 403) and is counterpart; PENDING; no OPEN dispute; not `is_payout_reserved`; ACCEPT → APPROVED + `reserve_refund(U8)` + apply `U8_ACCEPT` + audit `REFUND_PROPOSAL_APPROVED` + commit + dispatch; REJECT → REJECTED + audit + notify; plus `invalidate_pending(session, escrow, dispute_id)` used by U5
  - Result: U8 → P3
  - Deps: T097, T078 · Modules: refunds, payments, escrow
  - AC: U8-AC1…AC5, FR-041–FR-043
  - Tests: T105
  - Impl note: escrow read model reads proposals via refunds/queries.py; invalidate_pending(session, escrow, dispute_id, actor_id) is ready for U5 (Phase 6).

- [X] T099 [US5] Implement `backend/app/modules/refunds/schemas.py` + `router.py`: `POST /escrows/{id}/refund-proposals` (201, scope `refund.propose`), `POST …/{pid}/withdraw` (scope `refund.withdraw`), `POST …/{pid}/response` (200 reject / 202 accept, scope `refund.respond`)
  - Result: U7/U8 endpoints per openapi.yaml
  - Deps: T098 · Modules: refunds
  - AC: Contract match
  - Tests: T104, T105

- [X] T100 [US4] Extend `backend/app/modules/escrow/actions.py` and U4 detail with delivery (files), refund proposal and rules for RECORD_DELIVERY, CONFIRM_RELEASE, PROPOSE_REFUND, WITHDRAW_REFUND (proposer only), RESPOND_REFUND (counterpart only)
  - Result: UI actions for Phase 5 flows
  - Deps: T093, T099 · Modules: escrow
  - AC: Actions equal service guards
  - Tests: `backend/tests/unit/test_allowed_actions.py` extended
  - Impl note: Architecture rule refined: routers may also import other modules' `schemas` (shared response contracts such as EscrowDetail), never their services/repositories/models.

- [X] T101 [P] [US3] Write `backend/tests/unit/test_evidence_validation.py`: allowed types, disguised executable, oversize, too many files, invalid UTF-8 text, empty explanation
  - Result: Evidence validation proven
  - Deps: T089 · Modules: tests
  - AC: Pass
  - Tests: itself

- [X] T102 [US3] Write `backend/tests/api/test_delivery.py`: S2-AC1…AC8 (GOODS text-only ok under v1, SERVICES without file → 422, snapshot vs changed policy, blocked by proposal/dispute, wrong state, repeat replay, invalid file rejects whole submission, no attempt created)
  - Result: S2 verified
  - Deps: T093 · Modules: tests
  - AC: Pass
  - Tests: itself

- [X] T103 [US3] Write `backend/tests/api/test_release.py`: B4-AC1…AC5 and flow to RELEASED via FakeProviderAdapter + `apply`; HELD without delivery → 409; Seller → 404/403
  - Result: B4 verified
  - Deps: T094 · Modules: tests
  - AC: Pass
  - Tests: itself

- [X] T104 [US5] Write `backend/tests/api/test_refund_proposals.py`: U7-AC1…AC8 incl. re-propose after reject/withdraw, withdraw by counterpart → 403, delivery preserved after withdraw
  - Result: U7 verified
  - Deps: T099 · Modules: tests
  - AC: Pass
  - Tests: itself

- [X] T105 [US5] Write `backend/tests/api/test_refund_response.py`: U8-AC1…AC4, accept → REFUND_PENDING → REFUNDED to original source (Bank- and Gateway-funded), self-approval 403, stale responses 409
  - Result: U8 + P3 verified
  - Deps: T099 · Modules: tests
  - AC: Pass
  - Tests: itself

- [X] T106 [P] [US3] Write `backend/tests/api/test_file_download.py`: Buyer/Seller 200, other user 404, Admin without `DISPUTE_RESOLVE` 403/404, Merchant creds 401, headers present
  - Result: FR-088 verified
  - Deps: T091 · Modules: tests
  - AC: Pass
  - Tests: itself

**Checkpoint**: Full happy path HELD → DELIVERED → RELEASED and mutual refund work via API.

---

## Phase 6: Dispute Management

**Purpose**: U5, U6, evidence revisions, A1 review and decision, payout after decision.

- [X] T107 [US6] Create disputes models `backend/app/modules/disputes/models.py` + migration: `disputes` (`escrow_id` FK **unique**, `opened_by`, `opener_role`, `reason NOT NULL`, `status ∈ {OPEN, RESOLVED}`, `evidence_revision int NOT NULL DEFAULT 0`, `opened_at`, `resolved_at`), `dispute_evidence` (`author_id`, `author_role`, `explanation NOT NULL`, `revision int NOT NULL`, `UNIQUE (dispute_id, revision)`), `dispute_decisions` (`dispute_id` FK unique, `admin_id`, `outcome ∈ {RELEASE, REFUND}`, `reason CHECK (length(trim(reason)) > 0)`, `reviewed_revision int NOT NULL`, `decided_at`); add deferred FKs `evidence_files.dispute_evidence_id` and `refund_proposals.invalidated_by_dispute_id`; immutability triggers on evidence and decisions
  - Result: Dispute persistence per data-model.md §6
  - Deps: T088, T095 · Modules: disputes
  - AC: Second dispute insert for an escrow fails
  - Tests: T114
  - Impl note: migration `0008_disputes`. Extra DB backstops beyond data-model §6: `disputes_guard` trigger (no delete; identity columns immutable; revision never decreases; RESOLVED is final), `dispute_evidence_requires_open` insert trigger (U6-AC2), CHECKs on non-empty reason/explanation and `(status='RESOLVED') = (resolved_at IS NOT NULL)`.

- [X] T108 [US6] Implement U5 `open_dispute` in `backend/app/modules/disputes/service.py`: lock escrow; participant (not Admin/Merchant); state `HELD`/`DELIVERED`; no prior dispute (`DISPUTE_EXISTS`), not `is_payout_reserved` (`PAYOUT_RESERVED`); in one transaction create OPEN dispute, call `refunds.invalidate_pending`, if proof files/explanation supplied store as revision 1 (AS-17); notify counterpart; audit `DISPUTE_OPENED` (+ `REFUND_PROPOSAL_INVALIDATED`); route `POST /escrows/{id}/dispute` multipart (scope `dispute.open`)
  - Result: U5 atomic opening (FR-050, FR-051)
  - Deps: T107, T098, T091 · Modules: disputes, refunds, evidence
  - AC: U5-AC1…AC4
  - Tests: T114
  - Impl note: proof given at opening = explanation (+ optional files); files without an explanation → 422. Guard order: non-participant 404 → DISPUTE_EXISTS → state/PAYOUT_RESERVED. `uq_disputes_escrow_id` maps to DISPUTE_EXISTS.

- [X] T109 [US6] Implement U6 `add_evidence` in `backend/app/modules/disputes/service.py`: lock escrow then dispute; participant; status OPEN (`DISPUTE_CLOSED`); validate submission; append with `revision = evidence_revision + 1`; update dispute counter; audit `DISPUTE_EVIDENCE_ADDED`; route `POST /disputes/{id}/evidence` (scope `dispute.evidence`)
  - Result: Revisioned, append-only evidence (FR-052)
  - Deps: T108 · Modules: disputes, evidence
  - AC: U6-AC1…AC6
  - Tests: T115

- [X] T110 [US6] Implement dispute read model `get_dispute` (participants and Admin with `DISPUTE_RESOLVE`) and route `GET /disputes/{id}` incl. evidence list with file links and `evidence_revision`
  - Result: Both parties and Admin see evidence (AS-4); Merchant never
  - Deps: T109 · Modules: disputes
  - AC: Non-participant 404
  - Tests: T115

- [X] T111 [US6] Implement A1 `decide(session, admin, dispute_id, outcome, reason, reviewed_revision)` in `backend/app/modules/disputes/service.py`: require `DISPUTE_RESOLVE`; lock escrow then dispute; status OPEN (`DISPUTE_RESOLVED` otherwise; identical repeat → replay); not `is_payout_reserved`; `reviewed_revision == evidence_revision` else `STALE_EVIDENCE_REVISION`; reason non-empty; insert decision, dispute → RESOLVED; RELEASE → `reserve_release(A1)` + apply `A1_RELEASE`; REFUND → `reserve_refund(A1)` + apply `A1_REFUND`; audit `DISPUTE_RESOLVED` with reason; notify both; commit; dispatch
  - Result: Single reasoned final decision → P2/P3 (FR-053, FR-054)
  - Deps: T110, T077, T078 · Modules: disputes, payments, escrow
  - AC: A1-AC1…AC8
  - Tests: T116
  - Impl note: an identical repeat (same outcome, reason and reviewed_revision) with a new key returns the recorded result (202, no new attempt, no dispatch); any other decision on a RESOLVED dispute → 409 DISPUTE_RESOLVED.

- [X] T112 [US6] Implement admin dispute endpoints in `backend/app/modules/admin/router.py` + `schemas.py`: `GET /admin/disputes?status=`, `GET /admin/disputes/{id}` (`AdminDisputeReview`: dispute, escrow detail incl. delivery as context, attempts), `POST /admin/disputes/{id}/decision` (202, scope `admin.dispute_decision`), all `require_permission(DISPUTE_RESOLVE)`; both GETs record audit `ADMIN_VIEWED` (permission, filters/id, correlation id, no result data — spec FR-081, analysis C2) via a shared `admin_viewed(...)` dependency in `backend/app/modules/admin/deps.py`
  - Result: A1 HTTP surface
  - Deps: T111 · Modules: admin
  - AC: openapi.yaml admin dispute operations
  - Tests: T116
  - Impl note: decision idempotency records use actor_type USER (Admins are users; table CHECK allows USER/MERCHANT). `admin_viewed` runs before query validation, so a request with an invalid filter is still audited as an attempted view.

- [X] T113 [US6] Extend `backend/app/modules/escrow/actions.py` and U4 detail with dispute summary and rules: OPEN_DISPUTE, SUBMIT_EVIDENCE; with OPEN dispute remove RECORD_DELIVERY, CONFIRM_RELEASE, PROPOSE_REFUND, RESPOND_REFUND
  - Result: Dispute blocking reflected in UI actions
  - Deps: T109 · Modules: escrow
  - AC: FR-051
  - Tests: `backend/tests/unit/test_allowed_actions.py` extended
  - Impl note: OPEN_DISPUTE is offered alongside a PENDING proposal (opening invalidates it, FR-051); with an OPEN dispute the only action is SUBMIT_EVIDENCE.

- [X] T114 [US6] Write `backend/tests/api/test_dispute_open.py`: U5-AC1…AC4 (proposal INVALIDATED atomically, second dispute 409, repeat replay, wrong states incl. RELEASE_PENDING/REFUND_PENDING, Admin/Merchant/non-participant rejected, opening proof = revision 1)
  - Result: U5 verified
  - Deps: T108 · Modules: tests
  - AC: Pass
  - Tests: itself
  - Impl note: U5-AC5 race covered by a real two-thread test (committed DB) against both B4 and U8-accept.

- [X] T115 [US6] Write `backend/tests/api/test_dispute_evidence.py`: U6-AC1…AC7 (revision increments, after decision → 409, invalid file rejects whole submission, repeat replay, immutability, file access denied to Merchant/non-participant)
  - Result: U6 verified
  - Deps: T110 · Modules: tests
  - AC: Pass
  - Tests: itself

- [X] T116 [US6] Write `backend/tests/api/test_dispute_decision.py`: A1-AC1…AC8 (stale revision 409 then success, empty reason 422, second decision 409, no split option, permission check, payout FAILED/UNKNOWN keeps direction locked and blocks opposite payout, release without delivery allowed)
  - Result: A1 verified (incl. `ADMIN_VIEWED` on list/review)
  - Deps: T112 · Modules: tests
  - AC: Pass
  - Tests: itself

**Checkpoint**: Disputes resolve to a locked, provider-confirmed payout.

---

## Phase 7: Administration

**Purpose**: A2 policy, A3 analytics, A4 audit trail, A5 reconciliation and retry.

- [X] T117 [US9] Implement A2 `publish(session, admin, base_version, goods, services, reason)` in `backend/app/modules/policy/service.py`: require `POLICY_MANAGE`; base ≠ current → `STALE_POLICY_VERSION`; identical flags → return current (200, no version); insert `version = base + 1` (unique constraint backstop → 409); audit `POLICY_VERSION_PUBLISHED` with before/after; routes `GET /admin/policy`, `GET|POST /admin/policy/versions` in `backend/app/modules/admin/router.py` (GETs audited `ADMIN_VIEWED`) (`PolicyUpdateRequest` `extra="forbid"` rejects fees/currency/auto-release fields)
  - Result: A2 (FR-070)
  - Deps: T046, T112 · Modules: policy, admin
  - AC: A2-AC1…AC5
  - Tests: T123
  - Impl note: concurrent publishes from the same base race on `uq_policy_versions_version`, mapped to STALE_POLICY_VERSION (two-thread test). Empty/whitespace reason -> 422 REASON_REQUIRED.

- [X] T118 [US9] Implement A3 in `backend/app/modules/admin/analytics_service.py` + route `GET /admin/analytics`: require `ANALYTICS_VIEW`; validate `from < to` (`INVALID_INTERVAL`); single SQL aggregate per state (count, sum) filtered by escrow `created_at` (spec FR-071) and optional type; `held_amount_vnd` = HELD + DELIVERED + RELEASE_PENDING + REFUND_PENDING; `pending_funding_amount_vnd` = FUNDING_PENDING; released/refunded totals; `observed_at`, `simulated: true`; DB error → 503; each request audited `ADMIN_VIEWED` with filters
  - Result: A3 (FR-071)
  - Deps: T112 · Modules: admin
  - AC: A3-AC1…AC6
  - Tests: T124
  - Impl note: aggregate lives in `escrow/repository.state_totals` (exposed via escrow.service) so admin never touches escrow tables directly; window is [from, to) on escrow created_at; naive datetimes treated as UTC.

- [X] T119 [US9] Implement A4 in `backend/app/modules/audit/repository.py` + route `GET /admin/audit-events`: require `AUDIT_VIEW`; filters escrow reference, from/to, event_type; keyset cursor on `id`; masked actor display (e.g. `b***@demo.local`), sanitized details; each query audited `ADMIN_VIEWED` with filters (a new row — existing records never change); explicit 405 handlers for PUT/PATCH/DELETE on the collection and item paths
  - Result: Read-only audit trail (FR-072)
  - Deps: T016, T112 · Modules: audit, admin
  - AC: A4-AC1…AC4
  - Tests: T125
  - Impl note: masking/read model in `admin/audit_trail_service.py` (needs users + escrow lookups); output also includes `entity_type` and sanitized+masked `details`. Unknown escrow reference -> empty page. 405 handlers cover POST/PUT/PATCH/DELETE on the collection and GET/POST/PUT/PATCH/DELETE on `/audit-events/{id}`.

- [X] T120 [US7] Implement A5 query `query_status(session, admin, attempt_id)` in `backend/app/modules/admin/reconciliation_service.py`: require `RECONCILE`; attempt must be PENDING/UNKNOWN (final → return current, no provider call); adapter for the attempt's provider; `query_status(attempt.reference)` (`channel=STATUS_QUERY`) → `PaymentConfirmationService.apply` (which applies the FR-032 `NOT_FOUND` guard); `QueryUnavailable`/timeout → outcome `UNAVAILABLE`, nothing changes; audit `RECONCILIATION_QUERIED`; return `ReconciliationResult` with `retry_allowed`
  - Result: Same confirmation path as callbacks (FR-073)
  - Deps: T073 · Modules: admin, payments
  - AC: A5-AC1…AC3, AC7
  - Tests: T126
  - Impl note: `confirmation.apply_in_transaction` added (same logic, caller's transaction) so the applied result, RECONCILIATION_QUERIED audit and idempotency record commit together; the provider is queried BEFORE the transaction (no DB transaction held across network I/O). A query on an already-final attempt makes no provider call and returns outcome DUPLICATE.

- [X] T121 [US7] Implement A5 retry `retry_payout(session, admin, attempt_id, reason)` in `backend/app/modules/admin/reconciliation_service.py`: require `RECONCILE`; reason non-empty; lock escrow then attempt; attempt kind RELEASE/REFUND and status FAILED; escrow still in matching `RELEASE_PENDING`/`REFUND_PENDING`; no active or newer attempt (`RETRY_NOT_ALLOWED`); create linked attempt (same kind, provider, amount, counterparty; `retry_of_attempt_id`; trigger `A5_RETRY`; reason); audit `PAYOUT_RETRY_REQUESTED`; commit; dispatch; FUNDING retries always rejected (Buyer re-funds via B3)
  - Result: Safe same-direction retry (FR-027, AS-20)
  - Deps: T120 · Modules: admin, payments
  - AC: A5-AC4…AC6, AC8
  - Tests: T126
  - Impl note: eligibility in `payments.service.retry_blocker` (funding, not FAILED, escrow not awaiting this payout, retry already exists); `create_retry` copies kind/provider/counterparty from the failed attempt.

- [X] T122 [US7] Implement A5 routes in `backend/app/modules/admin/router.py`: `GET /admin/payment-attempts?status=` (default PENDING, UNKNOWN, FAILED payouts), `POST /admin/payment-attempts/{id}/status-query` (scope `admin.attempt_query`), `POST /admin/payment-attempts/{id}/retry` (202, scope `admin.attempt_retry`), `GET /admin/reconciliation-flags?status=` (read-only; no mutation route exists); both GETs audited `ADMIN_VIEWED`
  - Result: A5 HTTP surface
  - Deps: T121 · Modules: admin
  - AC: openapi.yaml A5 operations; no "mark success" route anywhere
  - Tests: T126
  - Impl note: `status` accepts a comma-separated list (style=form, explode=false); default worklist = PENDING/UNKNOWN of any kind + FAILED RELEASE/REFUND (FAILED funding excluded: the Buyer re-funds).

- [X] T123 [P] [US9] Write `backend/tests/api/test_policy.py`: A2-AC1…AC5 (new version only for later escrows, identical → no version, stale base 409, unsupported field 422, defaults, permission)
  - Result: A2 verified (incl. `ADMIN_VIEWED` on GETs)
  - Deps: T117 · Modules: tests
  - AC: Pass
  - Tests: itself

- [X] T124 [P] [US9] Write `backend/tests/api/test_analytics.py`: A3-AC1…AC6 (totals equal recomputed sums from factories across all states; FUNDING_PENDING excluded from held; RELEASE_PENDING with FAILED attempt counted once in held; empty → zeros; invalid interval 422; no writes)
  - Result: A3 verified (SC-008; incl. `ADMIN_VIEWED`)
  - Deps: T118 · Modules: tests
  - AC: Pass
  - Tests: itself

- [X] T125 [P] [US9] Write `backend/tests/api/test_audit_trail.py`: A4-AC1…AC4 (ordering, filters, no secrets — scan payloads for password/TOTP/token/client secret values used in the test, PUT/DELETE → 405, empty result, permission)
  - Result: A4 verified (incl. `ADMIN_VIEWED`, no secrets in it)
  - Deps: T119 · Modules: tests
  - AC: Pass
  - Tests: itself

- [X] T126 [US7] Write `backend/tests/api/test_reconciliation.py` (in-process mock providers): A5-AC1…AC8 — UNKNOWN funding query → HELD; query returns PENDING/timeout → unchanged; query NOT_FOUND → FAILED; funding FAILED → AWAITING_FUNDING and retry endpoint 409; payout FAILED → retry creates one linked attempt → RELEASED; retry while PENDING/UNKNOWN or after newer attempt → 409; no manual-success route (scan app routes); reason required; `NOT_FOUND` on a young attempt leaves it unresolved, on an old one → FAILED and reference voided; worklist/flag GETs audited `ADMIN_VIEWED`
  - Result: A5 verified
  - Deps: T122 · Modules: tests
  - AC: Pass
  - Tests: itself
  - Impl note: in-process FakeProviderAdapter tests plus `tests/payments/test_reconciliation_live.py` against the live simulated providers (UNKNOWN funding -> HELD via query; NOT_FOUND payout voided -> retry -> RELEASED). Also fixed evidence file ordering (store_files spaces created_at by 1 µs so coarse Windows clocks keep submission order).

**Checkpoint**: All Admin functions operate; stuck payments recoverable only through provider-confirmed paths.

---

## Phase 8: Merchant API

**Purpose**: Merchant credential management, B1.API, U4.API, ownership, documentation.

- [X] T127 [US8] Add Merchant credential management commands to `backend/app/cli.py`: `rotate-merchant-secret --client-id` (new secret printed once, old invalid immediately, audited) and `disable-merchant --client-id` (status DISABLED, audited); list command `list-merchants` (no secrets)
  - Result: Credential lifecycle without an in-app UI
  - Deps: T039 · Modules: cli, merchant
  - AC: Rotated old secret → 401; disabled → 401
  - Tests: `backend/tests/integration/test_cli_merchant_management.py`
  - Impl note: rotating a DISABLED client is refused; disabling is idempotent (one audit row). Audit events MERCHANT_SECRET_ROTATED / MERCHANT_DISABLED (add to the event catalogue in T159).

- [X] T128 [US8] Implement B1.API in `backend/app/modules/merchant/service.py`: resolve Buyer by `buyer_login_identifier`; Seller = client's bound Seller (`seller_login_identifier` if present must equal it → else `SELLER_NOT_BOUND` 403); call `escrow.service.create_escrow(..., merchant_client=client)` setting `created_via = MERCHANT`; idempotency actor = client (scope `merchant.escrow.create`)
  - Result: Merchant creation through the same B1 rules (FR-060)
  - Deps: T051, T038 · Modules: merchant, escrow
  - AC: B1.API-AC1…AC6
  - Tests: T131

- [X] T129 [US8] Implement U4.API in `backend/app/modules/merchant/service.py`: `get_own(reference)` and `list_own(cursor)` filtered by `merchant_client_id`; map to `MerchantEscrowStatus` (`reference`, `state`, `transaction_type`, `amount_vnd`, `pending_query_reference`, timestamps, `simulated`) — no evidence, dispute, audit or personal fields; read-only (no idempotency, no writes, no payment calls); read failures → 503 problem+json with no status data (U4.API-AC5)
  - Result: Ownership-scoped status (FR-061, FR-062, UQ-10)
  - Deps: T128, T079 · Modules: merchant
  - AC: U4.API-AC1…AC5
  - Tests: T131
  - Impl note: cross-client reads return 404 via `assert_escrow_visible` (ACCESS_DENIED audited, actor MERCHANT); own reads write nothing. Contract returns a plain array for the list, so the next-page cursor is sent in the `X-Next-Cursor` response header (exposed via CORS).

- [X] T130 [US8] Implement `backend/app/modules/merchant/router.py` + `schemas.py` (`MerchantCreateEscrowRequest`, `MerchantEscrowStatus`): `POST /merchant/escrows` (201), `GET /merchant/escrows`, `GET /merchant/escrows/{reference}` (404 for unknown or other client's); tag `merchant`, security `merchantBasic`; Swagger "Authorize" works with Basic
  - Result: B1.API / U4.API endpoints
  - Deps: T129 · Modules: merchant
  - AC: openapi.yaml merchant operations
  - Tests: T131
  - Impl note: `app/openapi_contract.py` assigns the contract's operationIds and per-operation security and declares humanSession/merchantBasic/providerSignature (table in code; the spec file is not read at runtime).

- [X] T131 [US8] Write `backend/tests/api/test_merchant_api.py`: B1.API-AC1…AC6 and U4.API-AC1…AC5 (two clients; cross-client reference 404; human-created escrow with same Seller invisible; response keys exactly the allowed set; polling does not change escrow or create attempts; forced read failure → 503 with no status data; Buyer can B2 and Seller can S1 a Merchant-created escrow)
  - Result: Merchant isolation verified
  - Deps: T130 · Modules: tests
  - AC: Pass
  - Tests: itself

- [X] T132 [P] [US8] Write `backend/tests/api/test_openapi_contract.py`: every `operationId` in `specs/001-eps-mvp-escrow/contracts/openapi.yaml` exists in the generated `/api/v1/openapi.json` with the same path/method; security schemes `humanSession`, `merchantBasic`, `providerSignature` declared
  - Result: Design contract ↔ implementation drift detected
  - Deps: T130, T122, T112, T099 · Modules: tests
  - AC: Pass
  - Tests: itself
  - Impl note: also asserts per-operation security requirements, unique operationIds, and that no undocumented mutating operation exists. Reads the contract from `specs/`, so it runs from the repo checkout (not inside the backend image).

- [X] T133 [P] [US8] Write `docs/api.md`: principals (session + CSRF, Merchant Basic, provider HMAC), Idempotency-Key rules, problem+json codes table, pending (202) semantics, Swagger/Postman walkthrough for B1.API and U4.API, export of a Postman collection to `docs/postman/eps-merchant.postman_collection.json`
  - Result: API documentation (constitution docs gate)
  - Deps: T130 · Modules: docs
  - AC: Walkthrough reproduces quickstart V14
  - Tests: manual (T163)
  - Impl note: written from the implemented codes/routes; Postman collection includes assertions. Manual walkthrough against the running stack is still pending (T163; Docker unavailable here).

**Checkpoint**: Backend feature-complete; all business logic proven by tests before UI work.

---

## Phase 9: Frontend

**Purpose**: Role-based SPA and Simulator console. Business rules stay in the backend; the UI
renders `allowed_actions` and server state only.

- [X] T134 Generate API types: run `npm run gen:api` against the running backend → commit `frontend/src/api/schema.d.ts`; add TanStack Query client + query-key factory in `frontend/src/api/queryClient.ts`
  - Result: Typed API layer
  - Deps: T021, T132 · Modules: frontend api
  - AC: `npm run typecheck` passes
  - Tests: typecheck
  - Impl note: schema.d.ts generated by openapi-typescript from the app's own OpenAPI document (`create_app().openapi()` dumped to a file — identical to the running server's; no live server needed). Backend refinement for typing: EscrowDetail's delivery/refund_proposal/dispute/current_attempt are now typed Pydantic models (were plain dicts), and EscrowSummary carries `allowed_actions` (used by the /app overview).

- [X] T135 Implement routing and layouts: `frontend/src/router.tsx` (routes from plan.md §5.1), `frontend/src/layouts/{PublicLayout,WorkspaceLayout,AdminLayout,RequireAuth,RequirePermission}.tsx` (guards use `GET /auth/me`; USER → `/app`, ADMIN → `/admin`), `frontend/src/components/SimulatedBanner.tsx` on every layout
  - Result: Role-based navigation shell
  - Deps: T134 · Modules: frontend layouts
  - AC: Admin cannot open `/app/*`; USER cannot open `/admin/*`; permission tiles hidden when missing
  - Tests: `frontend/src/layouts/guards.test.tsx`
  - Impl note: a 401 from any non-/auth/me request clears the cached user so the guards redirect to /login (QueryCache/MutationCache onError).

- [X] T136 [P] Implement shared components in `frontend/src/components/`: `Money.tsx` (`Intl.NumberFormat('vi-VN', {style:'currency', currency:'VND'})`, integer only), `ProblemAlert.tsx` (maps problem `code` to human text), `ConfirmDialog.tsx`, `FileUpload.tsx` (≤ 5 files, shows 10 MB/type hints; backend remains authoritative), `StateBadge.tsx`, `PaymentStatus.tsx` (PENDING/UNKNOWN → "Awaiting provider confirmation — ref PAY-…", never "Paid")
  - Result: Reusable accessible UI pieces
  - Deps: T134 · Modules: frontend components
  - AC: Labels and `aria-describedby` for errors
  - Tests: `frontend/src/components/components.test.tsx`

- [X] T137 [US1] Implement auth pages in `frontend/src/features/auth/`: `RegisterPage.tsx`, `EnrollMfaPage.tsx` (renders server `qr_svg` and code input), `LoginPage.tsx`, `LoginMfaPage.tsx`, logout action in layouts
  - Result: U1–U3 UI
  - Deps: T135, T136 · Modules: frontend auth
  - AC: Locked/invalid errors displayed from problem codes; no session created after registration
  - Tests: `frontend/src/features/auth/auth.test.tsx`

- [X] T138 [US4] Implement `frontend/src/features/escrows/EscrowListPage.tsx` used by `/app/buying` (role=BUYER) and `/app/selling` (role=SELLER) with state filter and cursor pagination; `/app` overview showing escrows whose `allowed_actions` is non-empty plus notifications
  - Result: Buyer and Seller dashboards
  - Deps: T135, T136 · Modules: frontend escrows
  - AC: U4-AC1, AC4 empty state
  - Tests: `frontend/src/features/escrows/list.test.tsx`

- [X] T139 [P] [US2] Implement `frontend/src/features/escrows/CreateEscrowPage.tsx` (Seller login identifier, type, amount digits-only, deliverable, criteria; idempotent mutation; redirect to detail)
  - Result: B1 UI
  - Deps: T135, T136 · Modules: frontend escrows
  - AC: Server validation errors mapped to fields
  - Tests: `frontend/src/features/escrows/create.test.tsx`

- [X] T140 [US4] Implement `frontend/src/features/escrows/EscrowDetailPage.tsx` (terms, policy snapshot, timeline, `PaymentStatus`, delivery, proposal, dispute summary) and `ActionPanel.tsx` rendering **only** `allowed_actions`; refetch every 3 s while `payment_status.is_pending`
  - Result: U4 detail and action hub
  - Deps: T136, T138 · Modules: frontend escrows
  - AC: No action shown that is not in `allowed_actions`
  - Tests: `frontend/src/features/escrows/ActionPanel.test.tsx`
  - Impl note: ActionPanel test checks every AllowedAction renders exactly its own control; polling verified with fake timers (stops when final).

- [X] T141 [US2] Implement action forms in `frontend/src/features/escrows/actions/`: `AcceptRejectTerms.tsx` (reason required on reject), `CancelEscrow.tsx`, `FundEscrow.tsx` (provider choice Bank/Gateway, explicit "I confirm the terms" checkbox → `terms_confirmed: true`)
  - Result: S1, B2, B3 UI
  - Deps: T140 · Modules: frontend escrows
  - AC: Funding shows pending state, not success
  - Tests: `frontend/src/features/escrows/actions/actions.test.tsx`

- [X] T142 [US3] Implement `frontend/src/features/delivery/DeliveryForm.tsx` (explanation + files, shows whether evidence is required from snapshot) and `ConfirmRelease.tsx` (confirmation dialog)
  - Result: S2, B4 UI
  - Deps: T141 · Modules: frontend delivery
  - AC: Multipart upload; validation errors shown
  - Tests: `frontend/src/features/delivery/delivery.test.tsx`

- [X] T143 [US5] Implement `frontend/src/features/refunds/RefundPanel.tsx` (propose with reason, withdraw if proposer, accept/reject if counterpart — all gated by `allowed_actions`)
  - Result: U7, U8 UI
  - Deps: T141 · Modules: frontend refunds
  - AC: Self-approval button never rendered
  - Tests: `frontend/src/features/refunds/refunds.test.tsx`

- [X] T144 [US6] Implement `frontend/src/features/disputes/{DisputePage,OpenDisputeForm,EvidenceForm,EvidenceList}.tsx` at `/app/escrows/:id/dispute` (revision numbers, author role, file downloads)
  - Result: U5, U6 UI
  - Deps: T141 · Modules: frontend disputes
  - AC: Evidence form hidden once RESOLVED
  - Tests: `frontend/src/features/disputes/disputes.test.tsx`

- [X] T145 [P] Implement `frontend/src/features/notifications/{NotificationBell,NotificationsPage}.tsx` (30 s polling, mark read)
  - Result: In-app notifications UI
  - Deps: T135 · Modules: frontend notifications
  - AC: Unread count updates after mark read
  - Tests: `frontend/src/features/notifications/notifications.test.tsx`

- [X] T146 [US6] Implement `frontend/src/features/admin/{DisputeQueue,DisputeReview}.tsx`: review shows agreement, delivery context, evidence with current revision, payment status; decision form (RELEASE/REFUND, reason required) submits `reviewed_revision`; on `STALE_EVIDENCE_REVISION` reloads and highlights new evidence
  - Result: A1 UI
  - Deps: T135, T136 · Modules: frontend admin
  - AC: No split/partial option exists
  - Tests: `frontend/src/features/admin/disputes.test.tsx`
  - Impl note: found and fixed a client bug: `useIdempotentMutation` reused the key for a CHANGED request after an error (would hit IDEMPOTENCY_KEY_REUSED after STALE_EVIDENCE_REVISION). The key is now reused only for an identical request fingerprint; all mutations pass their full content as variables.

- [X] T147 [P] [US9] Implement `frontend/src/features/admin/PolicyPage.tsx` (current flags, history, edit with reason, stale-version handling)
  - Result: A2 UI
  - Deps: T135 · Modules: frontend admin
  - AC: Only the two flags editable
  - Tests: `frontend/src/features/admin/policy.test.tsx`

- [X] T148 [P] [US9] Implement `frontend/src/features/admin/AnalyticsPage.tsx` (period + type filters, per-state table with `Money`, held/pending/final totals, observed time, "Simulated data" label)
  - Result: A3 UI
  - Deps: T135, T136 · Modules: frontend admin
  - AC: Pending shown separately from final
  - Tests: `frontend/src/features/admin/analytics.test.tsx`

- [X] T149 [P] [US9] Implement `frontend/src/features/admin/AuditPage.tsx` (filters, cursor paging, read-only table)
  - Result: A4 UI
  - Deps: T135 · Modules: frontend admin
  - AC: No edit/delete controls
  - Tests: `frontend/src/features/admin/audit.test.tsx`

- [X] T150 [US7] Implement `frontend/src/features/admin/ReconciliationPage.tsx` (attempt worklist by status, "Query provider" action, "Retry" only when `retry_allowed` with mandatory reason, read-only flags list)
  - Result: A5 UI
  - Deps: T135, T136 · Modules: frontend admin
  - AC: No "mark successful" control (A5-AC6)
  - Tests: `frontend/src/features/admin/reconciliation.test.tsx`

- [X] T151 [P] Implement Simulator console `frontend/simulator.html` + `frontend/src/simulator/{main.tsx,SimulatorPage.tsx,mockClient.ts}`: per-provider dispatch-mode toggle; instruction list with buttons Succeed, Succeed (hold), Fail, Fail (hold), Keep pending, Deliver held, Resend, Resend new id, Send mismatch, Send contradiction; banner "Simulated Provider Console — not part of EPS"; imports nothing from EPS auth/api modules
  - Result: Tester control panel (FR-031, research.md R13)
  - Deps: T065, T003 · Modules: frontend simulator
  - AC: Separate bundle; uses only `/mock-api`
  - Tests: `frontend/src/simulator/simulator.test.tsx`
  - Impl note: added `GET /control/providers` to the mock providers (mock side, not EPS) so the console shows the real dispatch mode; build verified: the simulator chunk and its shared React chunk contain no EPS API/auth code.

- [X] T152 Write cross-cutting frontend tests in `frontend/src/test/integration/`: idempotency key reused when a failed mutation is retried; 401 redirects to login; problem codes rendered; Money formatting; pending payment never labelled paid across Detail/List
  - Result: Frontend rules verified
  - Deps: T140–T150 · Modules: frontend tests
  - AC: `npm run test -- --run` green
  - Tests: itself
  - Impl note: test shims in `src/test/setup.ts` for jsdom↔undici (AbortSignal on Request; multipart encoding) — browser code paths unchanged. 93 frontend tests, typecheck clean, `npm run build` produces both bundles.

**Checkpoint**: All quickstart scenarios executable through the UI and Simulator.

---

## Phase 10: Testing and Deployment

**Purpose**: Cross-cutting verification suites, deployment validation, final documentation.

- [X] T153 [P] Write `backend/tests/api/test_authorization_matrix.py`: parametrize every protected route (from the app's route table) × {anonymous, non-participant user, Buyer, Seller, Admin without permission, Admin with permission, Merchant own, Merchant other, session without CSRF}; expected status table checked in; assert Merchant payloads never contain evidence/dispute/audit keys; every denied escrow-scoped request produced an `ACCESS_DENIED` audit row
  - Result: SC-006 (0 unauthorized reads/writes)
  - Deps: T131, T126 · Modules: tests
  - AC: Every cell matches expectation; new routes without a matrix entry fail the test
  - Tests: itself
  - Impl note: 43 route/method pairs × 9 callers = 387 cells checked; Admins on party routes get 403 ADMIN_NOT_PARTICIPANT (ACT-6). Scenario built so every allowed request fails on a business rule (tests access control only).

- [X] T154 Write `backend/tests/concurrency/test_races.py` (marker `concurrency`, `committed_db`, threads + `threading.Barrier`, 100 iterations each): B3∥B3; B2∥B3; B4∥U8-accept∥U5; U5∥U8-accept; U6∥A1; callback∥callback (same and new id); callback∥A5 query; A5 retry∥retry; A2∥A2; B1 same key ∥ same key; sweeper∥callback; A5 query (`NOT_FOUND`) ∥ late original dispatch. Named acceptance criteria: B2-AC4, B3-AC5, B4-AC6, U5-AC5, U8-AC5, P1-AC9, A5-AC7 (analysis M4). Invariants after each run: ≤ 1 active attempt, ≤ 1 successful funding, ≤ 1 successful payout, escrow state consistent with attempts, one audit row per committed transition, losers received 409 or replay
  - Result: SC-003 proven
  - Deps: T126, T116 · Modules: tests
  - AC: Zero invariant violations across all iterations
  - Tests: itself
  - Impl note: 13 scenarios (`EPS_RACE_ITERATIONS`, default 100) — 1,300 races, 0 invariant violations. Also: B4∥U8∥U5, U5∥U8, U6∥A1, sweeper∥callback, NOT_FOUND query∥late dispatch.

- [X] T155 [P] Write `backend/tests/api/test_idempotency_all_endpoints.py`: for every mutating endpoint (enumerated from route table): missing key → 400/422, same key + same body → identical status/body + `Idempotent-Replayed`, same key + different body → 409, same key by a different actor → independent
  - Result: FR-028 coverage complete
  - Deps: T131 · Modules: tests
  - AC: All endpoints covered
  - Tests: itself
  - Impl note: endpoints enumerated by their `require_idempotency_key` dependency (16); visibility is checked before idempotency (a foreign escrow is 404, not 409).

- [X] T156 [P] Write `backend/tests/payments/test_failure_scenarios_e2e.py` (HTTP through EPS + in-process mock providers): funding timeout → UNKNOWN → late success; funding FAILED → re-fund via Gateway; release FAILED → A5 retry → RELEASED; refund UNKNOWN → A5 query → REFUNDED; contradiction after cancellation stays flagged; duplicate callbacks never double-credit; accepted-but-unanswered attempt → UNKNOWN via sweeper → A5 query → applied once (complements T087)
  - Result: Payment failure scenarios proven end to end (SC-004)
  - Deps: T126 · Modules: tests
  - AC: Pass
  - Tests: itself
  - Impl note: `tests/payments/test_failure_scenarios_e2e.py`, real adapters ↔ live simulated providers.

- [X] T157 [P] Write `backend/tests/e2e/test_workflows.py`: quickstart V1 (happy path → RELEASED), V7 (mutual refund via Gateway source), V10 (stale revision then decision), V11 (failed payout + retry), V14 (Merchant flow), V15 (policy snapshot) as API-driven scripts using TOTP helper
  - Result: Business workflows proven across modules
  - Deps: T131 · Modules: tests
  - AC: Pass
  - Tests: itself
  - Impl note: users register + sign in with real TOTP (next-step code avoids the replay guard).

- [X] T158 [P] Write `backend/tests/perf/test_p95.py` (marker `perf`): seed 1,000 escrows; 20 concurrent clients performing list, detail and create for 60 s against a running backend; assert p95 ≤ 2 s
  - Result: SC-007 measured
  - Deps: T131 · Modules: tests
  - AC: p95 ≤ 2 s recorded in `docs/testing.md`
  - Tests: itself
  - Impl note: backend runs as a separate uvicorn process; p95 0.77 s overall (≤ 2 s) — `docs/perf/p95-latest.json`.

- [X] T159 [P] Write `backend/tests/api/test_security_hardening.py`: cookie flags (HttpOnly, SameSite=Lax, Secure when `COOKIE_SECURE=true`), CSRF enforcement on all mutating session routes, no secrets in logs (capture logging during register/login/seed) or audit details, Argon2id hash format, TOTP replay rejection, provider signature replay window
  - Result: Security requirements verified
  - Deps: T131 · Modules: tests
  - AC: Pass
  - Tests: itself
  - Impl note: CSRF check enumerates every non-GET route depending on the human session; secrets scan covers logs AND audit rows.

- [ ] T160 Validate Docker deployment: `scripts/smoke.sh` running `docker compose up -d --build`, waiting for healthchecks, asserting `/api/v1/health/ready`, mock `/health`, frontend 200, `alembic current` = head, then seeding Admin + Merchant; add `scripts/totp.py` helper (prints current code for a secret)
  - Result: One-command reproducible environment
  - Deps: T007, T151 · Modules: infra, scripts
  - AC: Smoke script exits 0 on a clean machine
  - Tests: `scripts/smoke.sh`
  - Impl note: NOT VERIFIED (no Docker). Written: `scripts/smoke.sh`, `scripts/init_env.py`, `scripts/totp.py` (scripts verified: totp == pyotp, init_env secrets valid/matching, `bash -n`). Same checks passed on the native stack. Fixed compose defects found in review: missing `frontend/.env` env_file; root-only `.dockerignore` (added backend/ and frontend/ ones).

- [X] T161 [P] Write `docs/architecture.md` (container/module diagrams, dependency rules, payment flow) and `docs/state-transitions.md` (escrow T1–T15 table, attempt/proposal/dispute/account machines, invalid transitions, provider outcome matrix)
  - Result: Architecture and state documentation
  - Deps: T157 · Modules: docs
  - AC: Matches implemented state machine table (link to test T049)
  - Tests: manual review
  - Impl note: `docs/architecture.md` (mermaid container + payment sequence), `docs/state-transitions.md` (T1–T15 from `state_machine.TRANSITIONS`, provider outcome matrix from `confirmation.py`).

- [X] T162 [P] Write `docs/database.md` (tables, constraints, triggers, lock order, migration workflow), `docs/setup.md` (quickstart, env vars, seeding, TLS reverse-proxy deployment note), `docs/testing.md` (suites, commands, business-rule → test file mapping for every FR in spec, coverage and perf results), update root `README.md`
  - Result: Constitution documentation gate satisfied
  - Deps: T158, T160 · Modules: docs
  - AC: Every FR-0xx appears in the testing map
  - Tests: manual review
  - Impl note: all 55 FRs mapped in `docs/testing.md` (scripted check: 55/55, every referenced test file exists); audit event catalogue added to `docs/database.md`.

- [X] T163 Execute quickstart.md V1–V17 manually against the Docker stack and record outcomes in `specs/001-eps-mvp-escrow/quickstart-results.md`
  - Result: Demonstration evidence
  - Deps: T160, T152 · Modules: docs
  - AC: All 17 scenarios pass or have a filed defect
  - Tests: manual
  - Impl note: **Deviation — executed against the NATIVE stack** (no Docker on the machine) with `scripts/run_quickstart.py` over HTTP (same calls as UI/Simulator); V1–V19 all PASS; V19 with the provider service really stopped/restarted. Found + fixed a real defect (CLI did not register escrow models). Human UI click-through and the Docker repeat remain open (see quickstart-results.md §5).

- [X] T164 Add `scripts/check.sh`: ruff, import-linter, `pytest --cov=app/modules --cov-fail-under=80` plus per-module gate ≥ 90 % for `escrow`, `payments`, `refunds`, `disputes` (via `coverage report --include`), concurrency suite, frontend typecheck + tests
  - Result: Single quality gate command
  - Deps: T154–T159 · Modules: scripts
  - AC: Exits non-zero on any failure
  - Tests: itself
  - Impl note: verified green end to end (QUICK=1): lint, alembic check, 979 tests 99 % coverage, per-module ≥ 90 %, frontend typecheck/tests/build.

---

## Dependencies & Execution Order

### Phase order (sequential)

```text
Phase 1 Foundation ──► Phase 2 Auth ──► Phase 3 Escrow ──► Phase 4 Payments ──► Phase 5 Delivery/Refund
                                                                                         │
                                         Phase 8 Merchant ◄── (needs Phase 3 + T079) ◄───┤
                                                                                         ▼
                                                              Phase 6 Disputes ──► Phase 7 Admin
                                                                                         │
                                                      Phase 9 Frontend (after Phase 8) ◄─┘
                                                                                         │
                                                                Phase 10 Testing & Deployment
```

- **Phase 4 is the integrity gate**: T081, T082, T084, T086 and T087 must pass before Phase 5 starts.
- **Phase 8** may start right after Phase 4 (needs T051, T038, T079) in parallel with Phases
  5–7 if staffed.
- **Phase 9** starts after Phase 8 (T132 contract test) so the generated types are stable;
  T151 (Simulator) may start right after Phase 4.
- **Phase 10** cross-cutting suites depend on all backend phases; T160 can run any time after
  T007 and is re-run at the end.

### Story completion order

US1 (Ph2) → US2 (Ph3–4) → US4 (Ph3–5) → US3 (Ph5) → US5 (Ph5) → US6 (Ph6) → US7, US9 (Ph7) →
US8 (Ph8) → UI for all (Ph9).

### Sequential chains that must not be parallelized

- T048 → T051 → T052/T053 (state machine before services)
- T067 → T072 → T073 → T074 → T075 → T076 (payments core and sweeper before funding)
- T073 → T077/T078 → T094/T098/T111 (reservation before release/refund/decision)
- T095 → T096 → T097 → T098 → T108 (refund lifecycle before dispute invalidation)
- T107 → T108 → T109 → T110 → T111 (dispute lifecycle before decisions)
- T120 → T121 → T122 (query before retry)

## Parallel Opportunities

| Phase | Parallel group |
|---|---|
| 1 | T002, T003, T004, T008 · then T005, T006 · T013, T014, T015, T018, T020, T021, T023 |
| 2 | T026, T027 · T042, T043, T044 |
| 3 | T049 · T058, T059, T060, T061 |
| 4 | T062 (mock) alongside T067–T068 (EPS) · T069, T070, T071 · T084, T085 |
| 5 | T089, T090 · T101, T106 |
| 7 | T123, T124, T125 |
| 8 | T132, T133 |
| 9 | T136, T139, T145, T147, T148, T149, T151 |
| 10 | T153, T155, T156, T157, T158, T159, T161, T162 |

### Parallel example — Phase 4

```bash
# Developer A (simulator):  T062 → T063 → T064 → T065 → T066
# Developer B (EPS core):   T067 → T068 → {T069, T070, T071 in parallel} → T072 → T073 → T074
# Then together:            T076, T077, T078 → tests T081–T086
```

## Implementation Strategy

### MVP first

1. Phases 1–4 → a buyer can create, have accepted and fund an escrow; every provider outcome
   handled correctly (financial core proven).
2. Phase 5 → complete happy path to RELEASED and mutual refund → **first demo (API + Swagger)**.
3. Phases 6–8 → disputes, administration, Merchant API.
4. Phase 9 → UI over a proven backend.
5. Phase 10 → hardening, evidence, documentation.

### Rules while implementing

- Write each task's tests in the same change; a money-path task is not done until its tests
  pass against PostgreSQL.
- Never bypass `EscrowStateMachine` or `PaymentConfirmationService`; the architecture test
  (T023) enforces this.
- Any deviation from spec/plan is raised explicitly (constitution VIII), never silently
  changed.
