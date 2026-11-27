# EPS Architecture

> Academic simulation. The Bank and Payment Gateway are simulated services; no real money moves.

## 1. Containers

```mermaid
flowchart LR
  subgraph Browser
    SPA["EPS web app<br/>(React, /)"]
    SIM["Simulated Provider Console<br/>(/simulator.html)"]
  end
  SPA -- "/api/v1 · session cookie + CSRF" --> API
  SIM -- "/mock-api/control" --> MOCK
  MERCH["Merchant client<br/>(Swagger / Postman)"] -- "/api/v1/merchant · HTTP Basic" --> API
  API["EPS backend<br/>FastAPI :8000"] -- "SQL" --> DB[("PostgreSQL<br/>eps")]
  API -- "instructions + status queries<br/>(HTTP, timeouts)" --> MOCK["Simulated providers<br/>Bank + Gateway :8100"]
  MOCK -- "signed callbacks (HMAC)" --> API
  MOCK -- "SQL" --> MDB[("PostgreSQL<br/>eps_mock")]
  API -- "evidence files" --> FS[("evidence volume")]
```

| Container | Code | Notes |
|---|---|---|
| EPS backend | `backend/app` | Modular monolith; the ONLY place business rules live |
| Simulated providers | `backend/mock_providers` | Separate service and database; never imports `app` (architecture test) |
| Frontend | `frontend/src` (EPS) and `frontend/src/simulator` (console) | Two independent bundles; the console imports no EPS code (build-verified) |
| Database | PostgreSQL 16 | Integrity backstops (CHECKs, partial unique indexes, triggers): see [database.md](database.md) |

## 2. Backend modules

Each module in `backend/app/modules/` follows the same structure: `router` → `service` →
`repository` → `models`, plus `schemas`.

| Module | Responsibility |
|---|---|
| `auth`, `users` | Registration with TOTP enrolment, two-step login, server sessions, CSRF, lockout, Admin permissions |
| `escrow` | Escrow aggregate; **`state_machine.py` is the only writer of `Escrow.state`**; `actions.py` holds the shared eligibility predicates |
| `payments` | Attempts, two-phase dispatch, provider adapters, the confirmation service, result-wait sweeper |
| `delivery`, `evidence` | S2 delivery; validated, content-addressed, immutable evidence files and authorized downloads |
| `refunds`, `disputes` | U7/U8 proposals; U5/U6 disputes with revisioned evidence; A1 decisions |
| `policy` | Versioned evidence policy and per-escrow snapshots (A2) |
| `admin` | A1–A5 HTTP surface, analytics, audit-trail read model, reconciliation |
| `merchant` | B1.API / U4.API for Merchant clients (HTTP Basic) |
| `audit`, `notifications` | Append-only audit log; in-app notifications |
| `core` | Errors (RFC 9457), idempotency, locking, clock, request context, authorization helpers |

### Dependency rules (enforced by `tests/unit/test_architecture.py`)

1. **Routers** import only their own module's service/schemas, other modules' `deps` and
   `schemas`, and `core`. They never import other modules' services, repositories or models.
2. **Repositories** are never imported across modules.
3. **Only `escrow/state_machine.py`** assigns `Escrow.state`.
4. **Only `payments/confirmation.py`** sets an attempt to SUCCEEDED or FAILED.
5. **Provider adapters** have no database access.
6. **`mock_providers`** never imports `app`.

Read-only `queries.py` modules (delivery, refunds, disputes, evidence) let `escrow.service`
build its read model without import cycles.

## 3. Command pattern (every state-changing use case)

1. **Visibility first.** `load_visible` runs before anything else. If the caller may not see
   the escrow, an `ACCESS_DENIED` audit row is committed and the answer is **404**, so the
   escrow's existence is not disclosed.
2. **One transaction.** `run_idempotent(...)` claims the `Idempotency-Key` and runs the command:
   - lock the rows in a fixed order: escrow → payment_attempts → refund_proposals → disputes;
   - re-check the guards;
   - apply the state machine;
   - write audit and notification rows;
   - store the response for replay.
3. **Provider call after commit.** Any provider call happens only after the commit
   (`dispatch_after_commit`). No database transaction is ever held open across network I/O.

`allowed_actions` and the service guards use the **same predicates** (`escrow/actions.py`), so
the UI can never offer an action the backend would refuse.

## 4. Payment flow

```mermaid
sequenceDiagram
  participant U as Buyer / Admin
  participant API as EPS command
  participant DB as PostgreSQL
  participant P as Simulated provider
  participant C as Confirmation service
  U->>API: fund / release / accept refund / decide / retry
  API->>DB: lock escrow, create attempt PENDING, move to *_PENDING, audit (one commit)
  API-->>U: 202 Accepted (pending, never "paid")
  API->>P: instruction (reference, amount, counterparty) – outside any transaction
  alt accepted
    API->>DB: record provider_ref
  else timeout / ambiguous
    API->>DB: attempt UNKNOWN (never FAILED)
  end
  P-->>C: signed callback (or Admin status query → same service)
  C->>DB: verify signature → lock escrow, attempt → dedupe → match every field → apply once
  Note over C,DB: SUCCEEDED → HELD / RELEASED / REFUNDED · FAILED funding → AWAITING_FUNDING · FAILED payout → stays *_PENDING (direction locked)
```

- **Direction of money.** Release always goes via the Bank to the Seller destination fixed at
  creation. Refund always goes via the original provider to the original source. No request
  parameter can redirect money.
- **No silent waiting.** A PENDING attempt with no result after `PROVIDER_RESULT_WAIT_SECONDS`
  is moved to UNKNOWN by the sweeper (audited, actor SYSTEM).
- **NOT_FOUND counts as FAILED only when** it is the answer to a status query and the attempt is
  older than the dispatch timeout plus `PROVIDER_NOT_FOUND_GRACE_SECONDS`. The provider voids
  the reference, so a late copy of the instruction can never execute (FR-032).
- **Retry (A5)** is allowed only after a provider-confirmed FAILED payout with no newer
  attempt. It creates one linked attempt with identical kind, provider, amount and
  counterparty. Funding is never retried by an Admin.
- **Bad provider messages** (mismatched, contradictory, unauthenticated or for an unknown
  reference) are stored, quarantined and flagged, and never applied. A flag closes only when a
  matching result arrives.

## 5. Frontend

- **Server state.** TanStack Query holds the server state; there is no client-side store.
  Types are generated from the backend's OpenAPI document (`src/api/schema.d.ts`).
- **Actions.** The `ActionPanel` renders only `allowed_actions`. The escrow detail page polls
  every 3 s while a payment is pending.
- **Idempotency keys.** `useIdempotentMutation` keeps one `Idempotency-Key` per user action and
  reuses it only for an identical retry.
- **Session.** A 401 on any request clears the cached user, and the route guards send them to
  `/login`.

## 6. Contracts

- **REST.** [`contracts/openapi.yaml`](../specs/001-eps-mvp-escrow/contracts/openapi.yaml) is
  the REST design contract. `tests/api/test_openapi_contract.py` fails if the generated
  `/api/v1/openapi.json` drifts from it (operations, operation IDs or security).
- **Providers.** [`contracts/payment-providers.md`](../specs/001-eps-mvp-escrow/contracts/payment-providers.md)
  is the provider protocol.
- **API guide.** See [api.md](api.md).
