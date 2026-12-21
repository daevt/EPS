# Implementation Plan: EPS MVP — Academic Escrow Payment Simulation

**Branch**: `001-eps-mvp-escrow` | **Date**: 2026-11-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-eps-mvp-escrow/spec.md`

**Design artifacts**: [research.md](research.md) · [data-model.md](data-model.md) ·
[contracts/openapi.yaml](contracts/openapi.yaml) ·
[contracts/payment-providers.md](contracts/payment-providers.md) · [quickstart.md](quickstart.md)

## Summary

Build the EPS MVP as a **modular monolith**: a FastAPI backend organized by business domain,
a PostgreSQL database guarded by row locks and constraints, a React SPA with role-based
workspaces, and a **separate simulated-provider service** (Bank + Gateway mocks with a tester
console). Every financial state change goes through two chokepoints: the
`EscrowStateMachine` (the only writer of `escrows.state`) and the
`PaymentConfirmationService` (the only code that finalizes a payment attempt, used by both
provider callbacks and Admin reconciliation). Correctness comes from three layers: service
guards under a per-escrow row lock, database constraints, and idempotency records.

## Technical Context

**Language/Version**: Python 3.12 (backend, mock providers); TypeScript 5 / Node 20 LTS (frontend)

**Primary Dependencies**: FastAPI 0.115, Pydantic 2, SQLAlchemy 2.0 (sync, psycopg 3),
Alembic 1.13, argon2-cffi, pyotp, cryptography (Fernet), httpx, segno, filetype,
pydantic-settings; React 18, Vite 5, React Router 6, TanStack Query 5, Tailwind CSS 3

**Storage**: PostgreSQL 16 (`eps`, `eps_test`, `eps_mock` databases); evidence files on a
Docker volume (content-addressed)

**Testing**: Pytest 8 (+ pytest-cov, real PostgreSQL), Vitest 2 + React Testing Library 16 +
MSW for API mocking

**Target Platform**: Linux containers via Docker Compose; modern evergreen browsers

**Project Type**: Web application (backend API + SPA) plus simulator service

**Performance Goals**: p95 ≤ 2 s for create/query at 20 concurrent sessions and 1,000
simulated escrows, excluding provider waiting (spec SC-007, report §3.5)

**Constraints**: Integer VND only; no real money/providers; provider dispatch timeout 5 s
(configurable); every money operation idempotent; zero double payouts under concurrency

**Scale/Scope**: Academic MVP — 26 use cases, 23 tables, 39 API operations, ~20 screens,
1 simulator page

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design (below).*

| Principle | Gate | Pre-design | Post-design evidence |
|---|---|---|---|
| I. Scope boundary | Only simulated providers; one Buyer/Seller/full VND; no partial/milestone/auto-release | PASS | Mocks are a separate simulated service ([R3](research.md)); no amount on refund proposals; no scheduler that releases funds; `currency='VND'` CHECK |
| II. Backend-authoritative lifecycle | Single state writer; S1 before funding; S2 never releases; B4 full guards | PASS | `EscrowStateMachine` transition table = spec T1–T15 ([data-model §4.1](data-model.md)); `allowed_actions` computed server-side |
| III. Provider-confirmed, idempotent money | Only matched provider success sets HELD/RELEASED/REFUNDED; UNKNOWN on timeout; retry only after confirmed failure; release via Bank; refund to original source; idempotency | PASS | Central `PaymentConfirmationService` ([data-model §8.3](data-model.md)); `ck_release_via_bank`; `funding_source_ref` NOT NULL from HELD onward; `idempotency_records`; partial unique indexes |
| IV. Dispute precedence & Admin accountability | Dispute invalidates proposal atomically; one reasoned final decision; no manual success | PASS | `disputes.escrow_id` unique; `dispute_decisions` reason CHECK + `reviewed_revision`; no endpoint mutates attempts/flags directly ([openapi](contracts/openapi.yaml)) |
| V. Security | Ordinary-only registration; pre-provisioned Admin; separate Merchant auth; RBAC + resource checks; MFA; no evidence/audit to Merchant; backend validation | PASS | Seed CLI for Admin/Merchant; HTTP Basic Merchant routes only; permission deps (ACT-5); Argon2id; TOTP; `MerchantEscrowStatus` minimal schema; Pydantic `additionalProperties:false` |
| VI. Data integrity & audit | Integer VND; attempt/provider refs; append-only audit; atomic transitions; constraints; policy snapshot | PASS | `bigint amount_vnd`; `audit_logs` append-only trigger; one-transaction command template; `policy_snapshots` |
| VII. Modular architecture | Domain modules; routers/services/repos/models/schemas/adapters separated; no business rules in UI | PASS | Module layout below; adapters without DB session |
| VIII. Incremental, tested | Tests for every critical rule incl. concurrency | PASS | Testing strategy §8; coverage gate ≥ 90 % on money modules |
| Stack constraint | No extra major frameworks without approval | PASS (approved) | TanStack Query and Tailwind CSS were explicitly requested in the `/speckit-plan` input (user approval); Pydantic is part of FastAPI. All other additions are small libraries, not frameworks ([R1](research.md)) |
| Documentation gate | Architecture, schema, API, state transitions, setup, tests documented | PASS | This plan, data-model, OpenAPI, quickstart; `docs/` targets listed in §9 |

**Result**: No violations. One justified structural addition is recorded in Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/001-eps-mvp-escrow/
├── spec.md
├── plan.md                    # this file
├── research.md                # Phase 0
├── data-model.md              # Phase 1
├── quickstart.md              # Phase 1
├── contracts/
│   ├── openapi.yaml           # EPS REST API contract
│   └── payment-providers.md   # adapter port, mock API, outcome matrix
├── checklists/requirements.md
└── tasks.md                   # Phase 2 (/speckit-tasks — not created here)
```

### Source Code (repository root)

```text
docker-compose.yml
mock_providers.env.example
docker/
└── postgres-init/01-create-databases.sql      # eps, eps_test, eps_mock
docs/
├── EPS_Report.pdf
├── architecture.md          # derived from this plan
├── database.md              # derived from data-model.md
├── state-transitions.md     # escrow / attempt / proposal / dispute machines
├── api.md                   # how to use Swagger, auth principals, idempotency
├── setup.md                 # quickstart + deployment notes (TLS proxy)
└── testing.md               # suites + business-rule → test mapping

backend/
├── pyproject.toml
├── Dockerfile
├── .env.example
├── alembic.ini
├── alembic/versions/
├── app/
│   ├── main.py                    # app factory, routers, problem+json handlers, OpenAPI
│   ├── config.py                  # pydantic-settings
│   ├── db.py                      # engine, Session factory, transaction helper
│   ├── cli.py                     # seed-admin, seed-merchant
│   ├── core/
│   │   ├── errors.py              # DomainError → problem+json codes
│   │   ├── idempotency.py         # Idempotency-Key dependency + record/replay
│   │   ├── security.py            # hashing, token gen, HMAC, Fernet
│   │   ├── principals.py          # HumanPrincipal, MerchantPrincipal
│   │   ├── locking.py             # lock_escrow(session, id) → SELECT … FOR UPDATE
│   │   └── clock.py               # injectable time (tests)
│   └── modules/
│       ├── auth/        router · service · repository · models (sessions, mfa_methods, login_challenges) · schemas · deps · mfa.py · passwords.py
│       ├── users/       service · repository · models (users, admin_permissions, payout_destinations)
│       ├── policy/      service · repository · models (policy_versions, policy_snapshots)
│       ├── escrow/      router · service · repository · models (escrows, escrow_terms) · schemas · state_machine.py · actions.py (allowed_actions)
│       ├── payments/    service · repository · models (payment_attempts, provider_messages, reconciliation_flags) · schemas
│       │   ├── confirmation.py          # PaymentConfirmationService
│       │   ├── callbacks_router.py      # /provider-callbacks/{provider}
│       │   └── providers/ base.py · bank.py · gateway.py · signing.py · fake.py
│       ├── delivery/    service · repository · models (deliveries)
│       ├── evidence/    router (downloads) · service · storage.py · validation.py · models (evidence_files)
│       ├── refunds/     router · service · repository · models (refund_proposals) · schemas
│       ├── disputes/    router · service · repository · models (disputes, dispute_evidence, dispute_decisions) · schemas
│       ├── admin/       router (A1–A5) · analytics_service.py · reconciliation_service.py · schemas
│       ├── merchant/    router · service · repository · models (merchant_clients) · deps (Basic auth) · schemas
│       ├── audit/       service (record) · repository · models (audit_logs) · sanitizer.py
│       └── notifications/ router · service · repository · models
├── mock_providers/
│   ├── main.py                    # separate FastAPI app (port 8100)
│   ├── models.py · db.py          # eps_mock database (create_all at startup)
│   ├── provider_router.py         # /bank/*, /gateway/*
│   ├── control_router.py          # /control/*
│   └── callback_sender.py         # signed callbacks to EPS
└── tests/
    ├── conftest.py                # PG fixtures, factories, clock, FakeProviderAdapter
    ├── unit/                      # state machine table, guards, sanitizer, signing, validation
    ├── integration/               # services + DB + constraints + triggers
    ├── api/                       # HTTP-level per use case, authz matrix, idempotency
    ├── payments/                  # confirmation service outcome matrix, mock-provider in-process
    ├── concurrency/               # threaded race tests (real commits)
    └── migrations/                # upgrade/downgrade on empty DB

frontend/
├── package.json · vite.config.ts · tailwind.config.ts · tsconfig.json · .env.example
├── index.html                     # EPS app entry
├── simulator.html                 # Simulated Provider Console entry (separate bundle)
└── src/
    ├── main.tsx · router.tsx
    ├── api/            client.ts (fetch + CSRF + Idempotency-Key) · schema.d.ts (generated) · queries/*.ts
    ├── layouts/        PublicLayout · WorkspaceLayout · AdminLayout · RequireAuth · RequirePermission
    ├── features/
    │   ├── auth/       RegisterPage · EnrollMfaPage · LoginPage · LoginMfaPage
    │   ├── escrows/    EscrowListPage · CreateEscrowPage · EscrowDetailPage · ActionPanel · StateBadge · PaymentStatus
    │   ├── delivery/   DeliveryForm
    │   ├── refunds/    RefundPanel
    │   ├── disputes/   DisputePage · EvidenceForm · EvidenceList
    │   ├── notifications/ NotificationBell · NotificationsPage
    │   └── admin/      DisputeQueue · DisputeReview · PolicyPage · AnalyticsPage · AuditPage · ReconciliationPage
    ├── components/     FileUpload · Money (VND formatter) · ConfirmDialog · ProblemAlert · SimulatedBanner
    ├── simulator/      main.tsx · SimulatorPage.tsx · mockClient.ts
    └── test/           setup.ts · msw handlers
```

**Structure Decision**: Web application layout (`backend/` + `frontend/`) with the simulated
providers as a second Python package inside `backend/` deployed as its own container. Each
backend domain module follows the same internal layering (router → service → repository →
models; schemas for I/O; adapters only in `payments/providers`).

---

## 1. Architecture

### 1.1 Container view

```mermaid
flowchart LR
    U[Buyer / Seller / Admin<br/>browser] -->|HTTPS in deploy, HTTP local| FE[frontend<br/>Vite / React SPA]
    T[Tester] --> SIMUI[simulator.html]
    FE -->|/api/v1 REST JSON<br/>cookie session + CSRF| BE[backend<br/>FastAPI modular monolith]
    M[Merchant client<br/>Swagger / Postman] -->|/api/v1/merchant<br/>HTTP Basic| BE
    BE -->|SQL| DB[(PostgreSQL 16<br/>eps)]
    BE -->|instructions / status query<br/>httpx, 5 s timeout| MP[mock-providers<br/>Bank + Gateway]
    MP -->|HMAC-signed callbacks| BE
    MP --> MDB[(PostgreSQL<br/>eps_mock)]
    SIMUI -->|/mock-api control| MP
    BE --> FS[(evidence volume)]
```

### 1.2 Backend module dependencies

```mermaid
flowchart TB
    subgraph API[Routers]
        rA[auth] --- rE[escrow] --- rR[refunds] --- rD[disputes] --- rAd[admin] --- rM[merchant] --- rC[provider callbacks] --- rN[notifications] --- rF[evidence files]
    end
    subgraph SVC[Services]
        auth --> users
        escrow --> users & policy & payments & delivery & evidence & audit & notifications
        refunds --> escrow & payments & audit & notifications
        disputes --> escrow & payments & evidence & refunds & audit & notifications
        admin --> disputes & policy & payments & audit
        merchant --> escrow
        payments --> SM[escrow.state_machine] & audit & notifications
        delivery --> evidence
    end
    API --> SVC
    SVC --> REPO[Repositories] --> DB[(PostgreSQL)]
    payments --> ADP[Provider adapters] --> MOCK[(mock-providers)]
```

Dependency rules (enforced in review and by an import-linter test):

1. Routers import only their module's service, schemas and `core`.
2. A service may call another module's **service**; it never imports another module's
   repository.
3. Only `escrow.state_machine` assigns `Escrow.state`; only
   `payments.confirmation` finalizes `PaymentAttempt.status`.
4. `payments.providers` imports nothing from `app.db` or any repository.
5. `escrow.service` → `payments.service` call direction for initiating money movement;
   `payments.confirmation` → `escrow.state_machine` for applying results. No cycle at import
   level (state machine is a leaf module).

### 1.3 Module responsibilities

| Module | Use cases | Responsibility |
|---|---|---|
| auth | U1, U2, U3 | Registration + TOTP enrollment, two-step login, sessions, CSRF, lockout |
| users | (U1) | Accounts, Admin permissions, payout destinations |
| policy | A2, (B1, S2) | Policy versions, snapshot capture |
| escrow | B1, B2, S1, B3 (initiation), B4 (initiation), U4 | Escrow aggregate, terms, state machine, `allowed_actions` |
| delivery | S2 | Delivery record + evidence policy enforcement |
| evidence | S2, U5, U6 | Upload validation, storage, authorized download |
| payments | P1, P2, P3, (B3, B4, U8, A1, A5) | Attempts, dispatch, adapters, callbacks, confirmation, flags |
| refunds | U7, U8 | Proposal lifecycle; acceptance reserves refund via payments |
| disputes | U5, U6, A1 | Dispute lifecycle, evidence revisions, decision → payments |
| admin | A1–A5 | Admin endpoints, analytics, reconciliation orchestration |
| merchant | B1.API, U4.API | Client auth, ownership-scoped create/read |
| audit | A4, all | Append-only events, sanitizer, query |
| notifications | (B1, S2, U7, U5, A1 …) | In-app notifications |

### 1.4 Key flow — B4 release with uncertain provider (sequence)

```mermaid
sequenceDiagram
    autonumber
    participant B as Buyer (SPA)
    participant API as escrow router
    participant ES as escrow.service
    participant PS as payments.service
    participant DB as PostgreSQL
    participant BA as BankAdapter
    participant MB as Bank mock
    participant CB as callbacks router
    participant CS as ConfirmationService

    B->>API: POST /escrows/{id}/release (Idempotency-Key)
    API->>ES: confirm_release(actor, id, key)
    ES->>DB: BEGIN; insert idempotency; SELECT escrow FOR UPDATE
    ES->>ES: guards: buyer, DELIVERED, policy ok, no proposal/dispute/payout
    ES->>PS: reserve_payout(RELEASE, BANK, seller_destination)
    PS->>DB: INSERT attempt PENDING; escrow→RELEASE_PENDING; audit; COMMIT
    API-->>B: 202 RELEASE_PENDING (query ref PAY-…)
    PS->>BA: dispatch(instruction)
    BA->>MB: POST /bank/instructions
    alt reply within 5 s
        MB-->>BA: 202 provider_ref
        PS->>DB: BEGIN; lock; attempt.provider_ref; COMMIT
    else timeout / 5xx
        PS->>DB: BEGIN; lock; attempt→UNKNOWN; audit; COMMIT
    end
    Note over MB: Tester chooses outcome in Simulator
    MB->>CB: signed callback SUCCEEDED
    CB->>CS: apply(VerifiedProviderResult)
    CS->>DB: BEGIN; record message; lock escrow, attempt; match; attempt→SUCCEEDED; escrow→RELEASED; audit; notify; COMMIT
    CB-->>MB: 200 {outcome: APPLIED}
```

---

## 2. Database design

Full schema, constraints, indexes, state diagrams and locking design:
**[data-model.md](data-model.md)**. Summary of the integrity mechanisms:

- **Per-escrow serialization**: every command and every provider confirmation starts with
  `SELECT … FROM escrows WHERE id = :id FOR UPDATE`; fixed lock order escrow → attempts →
  proposals → disputes.
- **Constraint backstops**: one active attempt per escrow, one successful funding, one
  successful payout, release only via Bank, one PENDING proposal, one dispute per escrow, one
  decision per dispute, Buyer ≠ Seller, positive integer VND, `currency = 'VND'`.
- **Immutability triggers**: `audit_logs` append-only; final payment attempts, final refund
  proposals, terms text, deliveries, evidence and decisions cannot be updated.
- **Idempotency**: `idempotency_records` unique per actor/scope/key with request hash; provider
  messages unique per provider message id.
- **No soft deletion**: records are never deleted; accounts/clients use `status = DISABLED`.

---

## 3. Payment provider architecture

Full contract: **[contracts/payment-providers.md](contracts/payment-providers.md)**.

- `PaymentProviderPort` protocol with `BankAdapter` (FUNDING, RELEASE, REFUND) and
  `GatewayAdapter` (FUNDING, REFUND), each with its own base URL and HMAC secret.
- Two-phase dispatch (commit reservation → HTTP → record outcome). Timeout, connection
  error or 5xx → `UNKNOWN`; never `FAILED`. A result-wait sweeper (FastAPI lifespan task)
  moves `PENDING` attempts with no result after `PROVIDER_RESULT_WAIT_SECONDS` to `UNKNOWN`.
- `NOT_FOUND` on status query is a confirmed failure only under spec FR-032: the mock voids the
  reference (later instructions rejected) and the attempt must be older than dispatch timeout
  + grace. Signatures are verified before deduplication (analysis H1).
- All results (callbacks and A5 status queries) flow into
  `PaymentConfirmationService.apply()`, which locks, matches (reference, kind, amount,
  currency, counterparty/source), classifies (`APPLIED`, `DUPLICATE`, `NON_FINAL`,
  `MISMATCH`, `CONTRADICTION`, `UNAUTHENTICATED`, `UNKNOWN_ATTEMPT`) and is the only code that
  finalizes attempts or triggers T7/T8/T14/T15.
- The mock service supports success, confirmed failure, pending, dispatch timeout, held
  (late) callback, duplicate callback (same and new message id), mismatch and contradiction,
  driven by the Simulator console or tests.

---

## 4. API design

Full contract: **[contracts/openapi.yaml](contracts/openapi.yaml)** (OpenAPI 3.1). The backend
also serves its generated document at `/api/v1/openapi.json` and Swagger UI at `/api/docs`; a
contract test asserts that every `operationId` in the design contract exists in the generated
document.

### 4.1 Use case → endpoint map

| UC | Method & path | Principal / permission | Success |
|---|---|---|---|
| U1 | `POST /auth/register`, `POST /auth/register/verify-mfa` | none | 201, 200 |
| U2 | `POST /auth/login`, `POST /auth/login/mfa` | none | 200 (+cookies) |
| U3 | `POST /auth/logout` | session (optional) | 204 |
| U4 | `GET /escrows`, `GET /escrows/{id}` | session, participant | 200 |
| U5 | `POST /escrows/{id}/dispute` (multipart) | session, participant | 201 |
| U6 | `POST /disputes/{id}/evidence` (multipart) | session, participant | 201 |
| U7 | `POST /escrows/{id}/refund-proposals`, `POST …/{pid}/withdraw` | session, participant / proposer | 201, 200 |
| U8 | `POST /escrows/{id}/refund-proposals/{pid}/response` | session, counterpart | 200 (reject) / 202 (accept) |
| B1 | `POST /escrows` | session, non-Admin | 201 |
| B2 | `POST /escrows/{id}/cancel` | session, Buyer | 200 |
| B3 | `POST /escrows/{id}/funding` | session, Buyer | 202 |
| B4 | `POST /escrows/{id}/release` | session, Buyer | 202 |
| S1 | `POST /escrows/{id}/seller-response` | session, Seller | 200 |
| S2 | `POST /escrows/{id}/delivery` (multipart) | session, Seller | 200 |
| A1 | `GET /admin/disputes[/{id}]`, `POST /admin/disputes/{id}/decision` | session, `DISPUTE_RESOLVE` | 200, 202 |
| A2 | `GET /admin/policy`, `GET|POST /admin/policy/versions` | session, `POLICY_MANAGE` | 200, 201/200 |
| A3 | `GET /admin/analytics` | session, `ANALYTICS_VIEW` | 200 |
| A4 | `GET /admin/audit-events` | session, `AUDIT_VIEW` | 200 |
| A5 | `GET /admin/payment-attempts`, `POST …/{id}/status-query`, `POST …/{id}/retry`, `GET /admin/reconciliation-flags` | session, `RECONCILE` | 200, 200, 202, 200 |
| P1–P3 | `POST /provider-callbacks/{bank|gateway}` | HMAC signature | 200 |
| B1.API | `POST /merchant/escrows` | Merchant Basic | 201 |
| U4.API | `GET /merchant/escrows[/{reference}]` | Merchant Basic, owner | 200 |
| — | `GET /files/{id}`, `GET /notifications`, `POST /notifications/{id}/read`, `GET /auth/me` | session | 200/204 |

### 4.2 Cross-cutting API rules

- **Errors**: RFC 9457 `application/problem+json` with stable `code` (`INVALID_STATE`,
  `BLOCKED_BY_PROPOSAL`, `BLOCKED_BY_DISPUTE`, `PAYOUT_RESERVED`, `ATTEMPT_ACTIVE`,
  `SELF_APPROVAL`, `NOT_PROPOSER`, `STALE_EVIDENCE_REVISION`, `STALE_POLICY_VERSION`,
  `RETRY_NOT_ALLOWED`, `EVIDENCE_REQUIRED`, `FILE_TYPE_NOT_ALLOWED`, `TOO_MANY_FILES`,
  `IDEMPOTENCY_KEY_REUSED`, `ACCOUNT_LOCKED`, `INVALID_CREDENTIALS`, `MFA_INVALID`, …) and
  `correlation_id`. Status mapping: 400 malformed, 401 unauthenticated, 403 wrong
  role/permission/self-action, 404 not found or not visible, 409 state conflict/stale/
  idempotency reuse, 413 upload too large, 422 validation, 423 locked, 503 temporarily
  unavailable.
- **Idempotency**: `Idempotency-Key` required on all mutating human/Merchant POSTs; replay
  returns the original status + body with `Idempotent-Replayed: true`.
- **Pending results**: money endpoints return `202` with the escrow in its pending state and
  the attempt reference; clients poll `GET /escrows/{id}` (TanStack Query refetch every 3 s
  while `payment_status.is_pending`).
- **Validation**: Pydantic models with `extra="forbid"`; amounts `int > 0`; string length caps;
  multipart validated before storage.

---

## 5. Frontend architecture

### 5.1 Routes and layouts

| Route | Layout / guard | Purpose | UC |
|---|---|---|---|
| `/` | PublicLayout | Landing + "simulated" notice | — |
| `/register`, `/register/verify` | PublicLayout | Register, scan QR, confirm code | U1 |
| `/login`, `/login/mfa` | PublicLayout | Two-step login | U2 |
| `/app` | WorkspaceLayout (RequireAuth, role USER) | Overview: action-needed escrows, notifications | U4 |
| `/app/buying` | WorkspaceLayout | **Buyer workspace**: escrows where I am Buyer | U4 |
| `/app/selling` | WorkspaceLayout | **Seller workspace**: escrows where I am Seller | U4 |
| `/app/escrows/new` | WorkspaceLayout | Create escrow form | B1 |
| `/app/escrows/:id` | WorkspaceLayout | Detail: terms, timeline, payment status, delivery, proposal, dispute; **ActionPanel renders only `allowed_actions`** | U4, S1, B2, B3, S2, B4, U7, U8, U5 |
| `/app/escrows/:id/dispute` | WorkspaceLayout | Dispute view, evidence list, submit evidence | U5, U6 |
| `/app/notifications` | WorkspaceLayout | Notifications | — |
| `/admin` | AdminLayout (RequireAuth, role ADMIN) | Admin home (tiles by permission) | — |
| `/admin/disputes`, `/admin/disputes/:id` | RequirePermission DISPUTE_RESOLVE | Queue, review (shows revision), decision form | A1 |
| `/admin/policy` | RequirePermission POLICY_MANAGE | Flags + history + reason | A2 |
| `/admin/analytics` | RequirePermission ANALYTICS_VIEW | Filters, per-state table, held/pending/final totals, "simulated" label | A3 |
| `/admin/audit` | RequirePermission AUDIT_VIEW | Filterable read-only list | A4 |
| `/admin/reconciliation` | RequirePermission RECONCILE | Pending/unknown/failed attempts, query, retry with reason, flags (read-only) | A5 |
| `/simulator.html` | separate bundle, no EPS auth | Simulated Provider Console | (FR-031) |

Merchant API is exercised via Swagger UI (`/api/docs`, Basic auth) or Postman — no Merchant UI.

### 5.2 Frontend rules

- **No business rules in components**: buttons come from `allowed_actions`; the UI never
  decides eligibility. Client-side validation is limited to form ergonomics (required fields,
  file size hint) and is always repeated by the backend.
- **API client** (`api/client.ts`): adds `X-CSRF-Token` from cookie, generates one
  `Idempotency-Key` (UUID) per user action and reuses it on retry, parses problem+json into a
  typed error shown by `ProblemAlert`.
- **Server state** via TanStack Query (query keys per resource; mutations invalidate the escrow
  detail/list); no global client store.
- **Money** rendered by `<Money>` using `Intl.NumberFormat('vi-VN', {style:'currency', currency:'VND'})`;
  inputs accept digits only.
- **Pending display**: PENDING/UNKNOWN attempts show "Awaiting provider confirmation — ref
  PAY-…", never "Paid".
- `SimulatedBanner` on every page; Tailwind for styling; accessible forms (labels, focus
  states, error text linked via `aria-describedby`).

---

## 6. Security design

| Concern | Design |
|---|---|
| Password hashing | Argon2id (`argon2-cffi` defaults); min length 8; generic login errors |
| Human MFA | TOTP (RFC 6238, 6 digits, 30 s, ±1 window); secret Fernet-encrypted; `last_used_step` blocks replay; enrollment token 15 min; login challenge 5 min / 5 tries |
| Lockout | 5 consecutive password or MFA failures → `locked_until = now + 15 min`; audited (FR-008) |
| Sessions | Opaque 256-bit token cookie `eps_session` (HttpOnly, SameSite=Lax, Secure when `COOKIE_SECURE=true`); SHA-256 stored; 30 min idle / 8 h absolute; logout revokes server-side |
| CSRF | Double-submit `eps_csrf` cookie + `X-CSRF-Token` header on all mutating session requests |
| RBAC | `role` + Admin permissions (ACT-5) via `require_permission(...)` dependency; Admin rejected on participant endpoints (ACT-6) |
| Resource ownership | Services load escrow and check participant/owner before any read or write; non-visible → 404 |
| Merchant auth | HTTP Basic on `/merchant/*` only; secret Argon2id-hashed; bound Seller enforced; response schema excludes evidence/audit |
| Provider auth | HMAC-SHA256 per provider, 5 min timestamp window, message-id dedupe |
| Secrets | Only from environment (`pydantic-settings`); `.env` git-ignored; `.env.example` with placeholders; seed CLI prints Admin TOTP secret / Merchant secret once; audit sanitizer strips secret-like keys; logs never include request bodies of auth routes |
| Uploads | Size/count/type (magic bytes) checks; content-addressed storage; download only by participants/Admin; `nosniff`, `attachment` disposition |
| Transport | TLS via reverse proxy in deployment; local Compose is HTTP on localhost only (documented exception) |
| CORS | Same-origin through Vite proxy in dev; explicit `CORS_ORIGINS` allowlist otherwise |

---

## 7. Development environment

### 7.1 Docker Compose services

| Service | Image / build | Ports | Depends on | Notes |
|---|---|---|---|---|
| `db` | `postgres:16` | 5432 | — | volume `pgdata`; init script creates `eps`, `eps_test`, `eps_mock`; healthcheck `pg_isready` |
| `backend` | `./backend` | 8000 | db (healthy) | entrypoint: `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000`; volume `evidence` |
| `mock-providers` | `./backend` (same image) | 8100 | db (healthy) | `uvicorn mock_providers.main:app --port 8100` |
| `frontend` | `./frontend` | 5173 | backend, mock-providers | Vite dev server; proxy `/api` → backend:8000, `/mock-api` → mock-providers:8100 |

### 7.2 Environment templates

`backend/.env.example`

```dotenv
APP_ENV=local
DATABASE_URL=postgresql+psycopg://eps:eps@db:5432/eps
TEST_DATABASE_URL=postgresql+psycopg://eps:eps@db:5432/eps_test
MFA_ENCRYPTION_KEY=change-me-generate-with-fernet
SESSION_IDLE_MINUTES=30
SESSION_ABSOLUTE_HOURS=8
COOKIE_SECURE=false
CORS_ORIGINS=http://localhost:5173
LOGIN_LOCK_THRESHOLD=5
LOGIN_LOCK_MINUTES=15
EVIDENCE_STORAGE_DIR=/data/evidence
EVIDENCE_MAX_FILE_MB=10
EVIDENCE_MAX_FILES=5
EVIDENCE_ALLOWED_TYPES=application/pdf,image/png,image/jpeg,text/plain
MOCK_BANK_BASE_URL=http://mock-providers:8100/bank
MOCK_GATEWAY_BASE_URL=http://mock-providers:8100/gateway
PROVIDER_BANK_HMAC_SECRET=change-me-bank
PROVIDER_GATEWAY_HMAC_SECRET=change-me-gateway
PROVIDER_DISPATCH_TIMEOUT_SECONDS=5
PROVIDER_RESULT_WAIT_SECONDS=120
PROVIDER_NOT_FOUND_GRACE_SECONDS=30
RESULT_SWEEPER_INTERVAL_SECONDS=15
PROVIDER_SIGNATURE_MAX_AGE_SECONDS=300
EPS_CALLBACK_BASE_URL=http://backend:8000/api/v1/provider-callbacks
```

`mock_providers.env.example`

```dotenv
MOCK_DATABASE_URL=postgresql+psycopg://eps:eps@db:5432/eps_mock
PROVIDER_BANK_HMAC_SECRET=change-me-bank
PROVIDER_GATEWAY_HMAC_SECRET=change-me-gateway
TIMEOUT_MODE_DELAY_SECONDS=8
```

`frontend/.env.example`

```dotenv
VITE_API_BASE=/api/v1
VITE_MOCK_API_BASE=/mock-api
```

### 7.3 Migration workflow

1. Change SQLAlchemy models → `alembic revision --autogenerate -m "<change>"`.
2. Hand-edit for partial indexes, CHECKs and triggers (autogenerate misses them).
3. `alembic upgrade head` locally; `alembic downgrade -1` must work.
4. `tests/migrations` upgrades an empty database to head and asserts constraints/triggers
   exist; runs in the default test suite.
5. The backend container always runs `alembic upgrade head` on start; seed data (policy v1)
   is part of the initial migration; Admin/Merchant seeding via CLI only.

---

## 8. Testing strategy

**Priority order**: financial state integrity → authorization → idempotency/concurrency →
API contract → UI. UI completeness never blocks a money-integrity test.

| Layer | Tooling | Scope | Key cases |
|---|---|---|---|
| Unit | Pytest | Pure logic | State machine table: every (state, trigger) pair → allowed target or `InvalidTransition` (10 states × all triggers); `allowed_actions` per role/state; HMAC sign/verify; TOTP window/replay; sanitizer; file validation (magic bytes, limits) |
| Integration (service + DB) | Pytest + PostgreSQL | Services with real constraints/triggers | Each T1–T15 transition with audit row; each guard rejection; constraint violations mapped to 409; immutability triggers raise; policy snapshot isolation |
| Payment state transitions | Pytest + FakeProviderAdapter and in-process mock-providers | `PaymentConfirmationService` outcome matrix | Every row of [payment-providers §4](contracts/payment-providers.md): success, confirmed failure, pending, timeout→UNKNOWN, late, duplicate (same/new id), mismatch, contradiction, bad signature, NOT_FOUND on query; FUNDING sets source; REFUND goes to original source; RELEASE only via Bank |
| API | Pytest + FastAPI TestClient | HTTP contract per use case | Every `<UC>-AC<n>` from spec; problem+json codes; 202 + pending display; contract test generated-vs-design `operationId`s |
| Authorization | Pytest parametrized matrix | Every protected endpoint × {anonymous, non-participant, Buyer, Seller, Admin without permission, Admin with permission, Merchant own, Merchant other} | Expected status per cell (403/404/401); Admin cannot be party; Merchant never sees evidence/audit fields; file download access (SC-006) |
| Idempotency | Pytest | All mutating endpoints | Same key + same body → identical replay, no extra rows; same key + different body → 409; keys scoped per actor |
| Concurrency | Pytest, threads + Barrier, real commits, 100 iterations | Races from spec edge cases | B3∥B3; B2∥B3; B4∥U8-accept∥U5; U5∥U8-accept; U6∥A1; callback∥callback; callback∥A5 query; A5 retry∥retry; A2∥A2; result-wait sweeper∥callback; A5 query (`NOT_FOUND`)∥late original dispatch; crash between reservation and dispatch (FR-083, FR-032). Invariants: ≤ 1 active attempt, ≤ 1 successful funding, ≤ 1 successful payout, final state consistent with attempts, audit count = transitions (SC-003) |
| Migrations | Pytest | Empty DB → head → -1 → head | Constraints/triggers present |
| Frontend | Vitest + RTL + MSW | Components & pages | ActionPanel renders exactly `allowed_actions`; pending attempt never shown as paid; VND formatting; Idempotency-Key reused on retry; problem+json errors displayed; route guards by role/permission; forms submit expected payloads |
| End-to-end (manual) | [quickstart.md](quickstart.md) V1–V17 | Demo | Scenario walkthrough |

Coverage gate: ≥ 90 % lines on `escrow`, `payments`, `refunds`, `disputes`; ≥ 80 % backend
overall. Performance smoke: seed 1,000 escrows, 20 concurrent clients on list/detail/create,
assert p95 ≤ 2 s (SC-007).

---

## 9. Documentation deliverables (constitution "Documentation & Quality Gates")

`docs/architecture.md` (§1), `docs/database.md` (data-model), `docs/state-transitions.md`
(four state machines + spec T-table), `docs/api.md` (principals, idempotency, errors, Swagger
usage), `docs/setup.md` (quickstart + TLS proxy deployment note), `docs/testing.md` (suite
layout + business-rule → test mapping). Each is updated in the same change as the code it
describes.

## 10. Incremental delivery order (input to `/speckit-tasks`)

1. Foundation: Compose, config, DB, migrations framework, problem+json, idempotency, audit,
   locking helper, test fixtures.
2. US1 Account access (auth, users, payout destination, seed CLI).
3. Payments core: attempts, adapters, mock-providers service, confirmation service, callbacks
   (tested against the outcome matrix before any UI).
4. US2 Create/accept/fund (B1, S1, B2, B3/P1) + policy snapshot.
5. US3 Deliver/release (S2, evidence, B4/P2) + US4 tracking.
6. US5 Refunds (U7, U8/P3).
7. US6 Disputes (U5, U6, A1).
8. US7 Reconciliation (A5).
9. US8 Merchant API.
10. US9 Policy/analytics/audit UI; Simulator UI polish; docs.

## Complexity Tracking

| Addition | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| Separate `mock-providers` container (same codebase/image) | Real HTTP boundary to simulate timeouts, late/duplicate callbacks and guarantee adapters cannot touch EPS state (user requirement, FR-031) | In-process fake cannot produce real timeouts or async callbacks; would blur the provider boundary |
| Repository layer per module | Explicitly requested; isolates SQL (locking queries) from business rules for testing | Direct ORM in services would mix `FOR UPDATE` plumbing into rule code |
