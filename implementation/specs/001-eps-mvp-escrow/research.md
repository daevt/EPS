# Phase 0 Research: EPS MVP

**Feature**: `001-eps-mvp-escrow` | **Date**: 2026-11-23 | **Spec**: [spec.md](spec.md)

Each entry records **Decision / Rationale / Alternatives considered**. Items marked
**(spec)** implement an approved spec clarification; the others are technical choices
that do not change business requirements.

---

## R1. Runtime versions and core libraries

- **Decision**: Python 3.12; FastAPI 0.115.x; Pydantic 2.x; SQLAlchemy 2.0 (synchronous ORM,
  `psycopg` 3 driver); Alembic 1.13.x; PostgreSQL 16. Node 20 LTS; React 18; TypeScript 5.x;
  Vite 5; React Router 6; TanStack Query 5; Tailwind CSS 3. Tests: Pytest 8, Vitest 2,
  React Testing Library 16.
- **Rationale**: Mature, mutually compatible versions; synchronous SQLAlchemy is simpler to
  reason about for row locking and transactions, and FastAPI runs sync endpoints in a
  threadpool, which is sufficient for 20 concurrent sessions.
- **Alternatives**: Async SQLAlchemy (more complexity, no benefit at this scale); SQLite for
  tests (rejected — no `SELECT … FOR UPDATE`, partial-index or trigger parity with PostgreSQL).

**Supporting libraries (not frameworks)**: `argon2-cffi` (password/secret hashing), `pyotp`
(TOTP), `cryptography` (Fernet encryption of MFA secrets), `httpx` (provider HTTP calls),
`segno` (QR code SVG), `filetype` (magic-byte file type detection), `python-multipart`
(uploads), `pydantic-settings` (config). Frontend dev-only: `openapi-typescript` (types
generated from the OpenAPI document).

## R2. Architecture style

- **Decision**: Modular monolith. One FastAPI application `app` with domain modules
  (`auth`, `users`, `escrow`, `policy`, `payments`, `delivery`, `evidence`, `refunds`,
  `disputes`, `admin`, `merchant`, `audit`, `notifications`). Each module has `router.py`,
  `service.py`, `repository.py`, `models.py`, `schemas.py`; payments additionally has
  `providers/` adapters and `confirmation.py`.
- **Module rules**: routers → own service only; services → own repository + other modules'
  **services** (never another module's repository or models for writes); only the `escrow`
  module's `EscrowStateMachine` changes `escrows.state`; only `payments.confirmation`
  turns an attempt final.
- **Rationale**: Constitution VII; one deployable keeps transactions local (no distributed
  transactions).
- **Alternatives**: Microservices (rejected — distributed transactions for every payout);
  flat layered app (rejected — weak domain boundaries).

## R3. Simulated providers as a separate process

- **Decision**: Bank and Gateway mocks run as a **separate service** `mock-providers`
  (same Python codebase, package `mock_providers`, own FastAPI app, own database `eps_mock`).
  EPS talks to it only over HTTP through adapters; the mock sends HMAC-signed callbacks to
  EPS. The tester control panel (spec FR-031, clarification Q3) is a separate frontend entry
  (`/simulator`) that calls only the mock service's control API.
- **Rationale**: Real HTTP gives realistic timeouts, late and duplicate callbacks, and makes it
  physically impossible for provider code to touch EPS tables (user requirement:
  "adapters must not modify escrow states directly").
- **Alternatives**: In-process fake adapter (rejected — can't produce real timeouts and blurs
  the boundary); third-party sandbox (rejected — constitution forbids real providers).

## R4. Provider interaction protocol

- **Decision**:
  1. **Dispatch**: EPS `POST {mock}/{bank|gateway}/instructions` with the EPS attempt
     reference (provider-side idempotency key), kind, amount, currency, counterparty and
     callback URL. Mock replies `202 {provider_ref, status: PENDING}`.
  2. **Result**: when the tester chooses an outcome, the mock sends `POST
     /api/v1/provider-callbacks/{provider}` signed with HMAC-SHA256
     (`X-Provider-Signature`, `X-Provider-Timestamp`, `X-Provider-Message-Id`).
  3. **Status query** (A5): `GET {mock}/{provider}/instructions/{eps_reference}` returns the
     current authoritative status, signed the same way.
  4. Dispatch timeout (`PROVIDER_DISPATCH_TIMEOUT_SECONDS`, default 5), connection error, or 5xx
     → attempt `UNKNOWN` (never FAILED). A `PENDING` attempt with no result after
     `PROVIDER_RESULT_WAIT_SECONDS` (default 120) is set to `UNKNOWN` by the result-wait
     sweeper (an in-process periodic task started in the FastAPI lifespan, every 15 s).
     (spec FR-026, AS-6, AS-11)
  5. Status query answer `NOT_FOUND` (spec FR-032, AS-22): when the mock answers `NOT_FOUND`
     it **records a tombstone** for that reference, and any later instruction with that
     reference is rejected (`409 REFERENCE_VOIDED`) and never executed. EPS accepts
     `NOT_FOUND` as confirmed FAILED only if the attempt is older than
     `PROVIDER_DISPATCH_TIMEOUT_SECONDS + PROVIDER_NOT_FOUND_GRACE_SECONDS` (default 5 + 30);
     a younger attempt stays unresolved. Together these rule out a retry coexisting with a
     late original instruction (the double-payout race found in analysis C1).
- **Rationale**: Mirrors common PSP patterns (async instruction + webhook + status API);
  HMAC signatures satisfy "authenticate provider confirmations" (§3.5).
- **Alternatives**: Synchronous final result in the dispatch response (rejected — cannot
  simulate late callbacks); mTLS (overkill for local academic setup).

## R5. Mock control panel behaviour (spec Q3)

- **Decision**: Mock control API per provider:
  - `dispatch_mode`: `NORMAL` | `TIMEOUT` (mock records the instruction but delays its
    reply beyond EPS's timeout → EPS sees UNKNOWN while the provider actually holds it).
  - Per instruction actions: `succeed`, `fail` (no money moved), `keep pending`,
    `hold callback` (outcome set but callback not sent → "late"), `deliver callback`
    (send held callback now), `resend callback` (duplicate), `send mismatched callback`
    (wrong amount — tests quarantine).
- **Rationale**: Covers every spec outcome (success, failure, unknown, late, duplicate,
  mismatch) on demand for manual demo and automated tests.
- **Alternatives**: Amount-based magic values (rejected in clarification).

## R6. Transactions, locking and idempotency

- **Decision**:
  - PostgreSQL `READ COMMITTED` + **pessimistic row lock on the escrow row**
    (`SELECT … FOR UPDATE`) at the start of every state-changing command, including provider
    confirmations. Lock order is always escrow → child rows, preventing deadlocks.
  - After locking, the service re-reads and re-validates state and guards, then writes the
    transition, child rows, audit events, notifications and the idempotency record **in the
    same transaction**.
  - Database constraints are the second line of defence (partial unique indexes: one
    non-final attempt per escrow, one successful funding, one successful payout, one
    PENDING refund proposal, one dispute per escrow; CHECK constraints for amounts, Buyer ≠
    Seller, release-via-Bank). A violation maps to `409 CONFLICT`.
  - Provider HTTP calls happen **outside** the database transaction: Tx1 reserves and creates
    the attempt (PENDING) and commits; the adapter dispatches; Tx2 records the dispatch
    outcome (`provider_ref` or `UNKNOWN`). A callback that arrives before Tx2 is still
    matched by the EPS attempt reference.
  - **Idempotency**: every mutating human/Merchant request carries an `Idempotency-Key` header
    (client-generated UUID per user action, spec AS-12). `idempotency_records` has a unique
    constraint on `(actor_type, actor_id, scope, key)` plus a SHA-256 hash of the normalized
    request. Same key + same hash → stored response is replayed (`Idempotent-Replayed: true`);
    same key + different hash → `409 IDEMPOTENCY_KEY_REUSED`. The record is inserted in the
    business transaction, so a concurrent duplicate blocks on the unique index and then
    replays.
  - Provider messages are deduplicated by `(provider, provider_message_id)` and by attempt
    finality (a final attempt never changes).
- **Rationale**: Row locks give simple, provable "first committed transition wins" semantics
  (spec edge cases); constraints catch any code path that forgets a guard.
- **Alternatives**: `SERIALIZABLE` isolation with retries (harder to test deterministically);
  optimistic version columns only (still needs constraints; retries leak into UX).

## R7. Human authentication and sessions

- **Decision**:
  - Passwords: Argon2id (`argon2-cffi` defaults), min 8 characters (FR-008).
  - MFA (spec Q2): TOTP (RFC 6238, 30 s step, 6 digits, ±1 step window) via `pyotp`; secret
    encrypted at rest with Fernet (`MFA_ENCRYPTION_KEY`); `last_used_step` stored to reject
    replay. Enrollment returns an `otpauth://` URI and a QR SVG (generated server-side with
    `segno`) once.
  - Login is two steps: password → short-lived `login_challenge` (5 min, max 5 attempts) →
    TOTP → session. Password and MFA failures both count towards the 5-failure / 15-minute
    lockout (FR-008).
  - Sessions: opaque 256-bit random token in cookie `eps_session` (`HttpOnly`,
    `SameSite=Lax`, `Secure` outside local dev); only its SHA-256 hash is stored. Idle timeout
    30 min, absolute lifetime 8 h (configurable; spec UQ-4). Logout sets `revoked_at`.
  - CSRF: double-submit token — readable cookie `eps_csrf` echoed in `X-CSRF-Token` on every
    mutating request.
- **Rationale**: Server-side sessions make logout invalidation exact (FR-003), unlike
  stateless JWTs.
- **Alternatives**: JWT access/refresh tokens (revocation needs a denylist anyway); bcrypt
  (fine, Argon2id is the current recommendation).

## R8. Authorization model

- **Decision**: Three layers enforced by FastAPI dependencies + service checks:
  1. **Principal type**: human session, Merchant client, or provider signature — each endpoint
     group accepts exactly one.
  2. **Role/permission**: `role ∈ {USER, ADMIN}`; Admin endpoints require the specific
     permission (`DISPUTE_RESOLVE`, `POLICY_MANAGE`, `ANALYTICS_VIEW`, `AUDIT_VIEW`,
     `RECONCILE`) (spec ACT-5, FR-075). Admin accounts are rejected on participant endpoints
     (ACT-6).
  3. **Resource**: the service loads the escrow and checks the caller is its Buyer/Seller (or
     owning Merchant client). Not-a-participant returns `404 NOT_FOUND` (no existence leak).
- Each escrow response includes server-computed `allowed_actions` for the caller, so the UI
  never re-implements rules (constitution II, VII).

## R9. Merchant client authentication

- **Decision**: HTTP Basic (`client_id:client_secret`) over the Merchant routes only; secret is
  32 random bytes (base64url) shown once by the seed CLI and stored Argon2id-hashed. Human
  login rejects these credentials (they don't exist in `users`). Swagger UI supports Basic auth
  for manual testing.
- **Alternatives**: OAuth2 client-credentials token endpoint (adds a token store for no MVP
  benefit); API key header (equivalent, Basic is better tooled).

## R10. Evidence file handling (spec Q2, AS-9)

- **Decision**: Multipart uploads; each file checked for size (≤ 10 MB), count (≤ 5), and real
  type by magic bytes (`filetype`) for PDF/PNG/JPEG; plain text accepted only if valid UTF-8
  with no NUL bytes. Files stored on a Docker volume under content-addressed keys
  (`sha256/ab/cd/<hash>`), metadata in `evidence_files`. Downloads stream through an
  authorized endpoint with `Content-Disposition: attachment` and `X-Content-Type-Options:
  nosniff`. Whole submission is validated before any file is written (no partial receipt).
- **Alternatives**: Object storage (MinIO) — another service, not needed for MVP; storing
  bytes in PostgreSQL — bloats backups.

## R11. Audit trail immutability

- **Decision**: `audit_logs` written via `audit.service.record()` inside the same transaction as
  the change. A PostgreSQL trigger raises on `UPDATE`/`DELETE` of `audit_logs`; the
  application role has no code path to mutate. A sanitizer strips keys named like
  `password`, `secret`, `token`, `code`, `otp`.
- **Alternatives**: Separate append-only store (overkill).

## R12. Notifications (spec AS-7)

- **Decision**: In-app only: `notifications` rows created in the same transaction as the
  triggering change; the UI polls `GET /notifications` via TanStack Query (30 s refetch).
- **Alternatives**: WebSockets/SSE (extra moving parts), email (out of scope).

## R13. Frontend structure

- **Decision**: Vite multi-page build with two entries: `index.html` (EPS app) and
  `simulator.html` (mock control panel — no EPS auth code, separate API client). TanStack
  Query for server state, React Router for routing, Tailwind for styling, no global state
  library. API types generated with `openapi-typescript` from the backend's OpenAPI.
- **Rationale**: Keeps the provider console clearly outside the EPS interface (spec Q3).

## R14. Containerization and configuration

- **Decision**: Docker Compose services: `db` (postgres:16, init script creates `eps`,
  `eps_test`, `eps_mock`), `backend` (runs `alembic upgrade head` then `uvicorn`),
  `mock-providers` (same image, `uvicorn mock_providers.main:app`), `frontend` (Vite dev
  server, proxies `/api` → backend and `/mock-api` → mock-providers). Config via
  `pydantic-settings` reading environment; `.env.example` templates committed, real `.env`
  git-ignored. Seed CLI: `python -m app.cli seed-admin`, `seed-merchant`.
- **TLS**: §3.5 requires TLS; local Compose runs plain HTTP on localhost. Deployment guide
  places a TLS-terminating reverse proxy in front and sets `COOKIE_SECURE=true`. Documented
  as a local-dev exception, not a production configuration.

## R15. Testing approach

- **Decision**: Backend tests run against real PostgreSQL (`eps_test`), each test in a
  transaction rolled back, except concurrency tests that need real commits (they use a
  truncate fixture). Provider interaction tested two ways: a `FakeProviderAdapter` for unit
  and service tests, and the real `mock-providers` app mounted in-process via `httpx`
  `ASGITransport` for integration tests. Concurrency tests use threads + `threading.Barrier`
  against separate sessions. Coverage gate: `escrow`, `payments`, `refunds`, `disputes`
  modules ≥ 90 % line coverage.

All Technical Context unknowns are resolved; no `NEEDS CLARIFICATION` remains.
