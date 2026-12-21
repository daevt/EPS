# Quickstart & Validation Guide: EPS MVP

**Feature**: `001-eps-mvp-escrow` | [plan.md](plan.md) | [openapi.yaml](contracts/openapi.yaml) |
[payment-providers.md](contracts/payment-providers.md)

This guide proves the MVP works end to end once implemented. It is a run/validation guide,
not implementation instructions. All money and providers are **simulated**.

## 1. Prerequisites

- Docker Desktop (Compose v2), Git.
- An authenticator app (e.g. any TOTP app) for manual login, or the `scripts/totp.py` helper.
- Free ports: 5173 (frontend), 8000 (backend), 8100 (mock providers), 5432 (PostgreSQL).

## 2. Start the stack

```bash
cp backend/.env.example backend/.env
cp mock_providers.env.example mock_providers.env
cp frontend/.env.example frontend/.env
docker compose up --build -d          # db, backend (runs `alembic upgrade head`), mock-providers, frontend
docker compose ps                     # all services healthy
```

Expected: `http://localhost:8000/api/docs` (Swagger UI), `http://localhost:5173` (EPS app),
`http://localhost:5173/simulator.html` (Simulated Provider Console).

## 3. Seed privileged identities (pre-provisioning)

```bash
docker compose exec backend python -m app.cli seed-admin --login admin@eps.local --name "Admin One"
#  → prints the TOTP secret + otpauth URI ONCE; add it to your authenticator. All 5 permissions granted.
docker compose exec backend python -m app.cli seed-merchant --name "Demo Marketplace" --seller-login seller@demo.local
#  → prints client_id and client_secret ONCE (seller account must already be registered + active)
```

## 4. Database migration workflow

```bash
docker compose exec backend alembic revision --autogenerate -m "describe change"   # review the file!
docker compose exec backend alembic upgrade head
docker compose exec backend alembic downgrade -1                                    # verify reversibility
docker compose exec backend pytest tests/migrations -q                             # empty-DB upgrade test
```

Every schema change ships as a reviewed migration; triggers and partial indexes are written
by hand in migrations (autogenerate does not detect them).

## 5. Run the test suites

```bash
docker compose exec backend pytest -q                              # all backend tests (uses eps_test DB)
docker compose exec backend pytest -m "concurrency" -q             # concurrency suite
docker compose exec backend pytest --cov=app/modules --cov-report=term-missing
docker compose exec frontend npm run test -- --run                 # Vitest + RTL
docker compose exec frontend npm run typecheck
```

Expected: all green; coverage of `escrow`, `payments`, `refunds`, `disputes` modules ≥ 90 %.

## 6. Manual validation scenarios

Register two ordinary accounts first (U1): `buyer@demo.local` and `seller@demo.local`, each
enrolling TOTP. Log in as each in separate browser profiles (U2).

| # | Scenario | Steps | Expected | Spec refs |
|---|---|---|---|---|
| V1 | Happy path → RELEASED | Buyer creates GOODS escrow 1,500,000 VND → Seller accepts → Buyer funds via Bank → in Simulator click **Succeed** → Seller records delivery (text only) → Buyer confirms acceptance → Simulator **Succeed** on release | States: AWAITING_SELLER → AWAITING_FUNDING → FUNDING_PENDING → HELD → DELIVERED → RELEASE_PENDING → RELEASED; Seller destination matches `SIM-BANK-…` | B1, S1, B3, P1, S2, B4, P2 |
| V2 | Services require evidence | Create SERVICES escrow; fund; Seller records delivery with no file | 422 `EVIDENCE_REQUIRED`; with a PDF it succeeds | S2-AC2, AS-15 |
| V3 | Timeout ≠ failure | Set Bank dispatch mode **TIMEOUT**; Buyer funds | Attempt UNKNOWN, escrow FUNDING_PENDING; Cancel and Fund buttons absent; API returns 409 | P1-AC3, B2-AC2 |
| V4 | Late callback | From V3, Simulator **Succeed (hold)** then **Deliver held** | Escrow HELD exactly once | P1-AC4 |
| V5 | Duplicate callback | After V4, **Resend** and **Resend new id** | Ack `DUPLICATE`; no second credit; audit shows both messages | P1-AC5 |
| V6 | Confirmed funding failure | Fund, then **Fail** | Escrow back to AWAITING_FUNDING; Buyer may fund again (choose Gateway) | P1-AC2, AS-5 |
| V7 | Mutual refund via original source | Gateway-funded HELD escrow → Seller proposes refund → Buyer accepts → **Succeed** | REFUND_PENDING → REFUNDED; refund instruction sent to Gateway with original `SIM-GW-TOK-…` | U7, U8, P3, FR-023 |
| V8 | Self-approval blocked | Proposer tries to accept own proposal | 403 `SELF_APPROVAL` | U8-AC3 |
| V9 | Dispute invalidates proposal | With PENDING proposal, Buyer opens dispute | Proposal INVALIDATED; delivery/release buttons gone | U5-AC1 |
| V10 | Stale evidence revision | Admin opens dispute review (revision n); Seller adds evidence; Admin submits decision with n | 409 `STALE_EVIDENCE_REVISION`; resubmit with n+1 succeeds | A1-AC2 |
| V11 | Failed payout + retry | Admin decides RELEASE → Simulator **Fail** → A5 retry with reason → **Succeed** | First attempt FAILED, escrow stays RELEASE_PENDING; linked retry attempt; RELEASED | P2-AC2, A5-AC4 |
| V12 | Unknown payout → query | Release with dispatch TIMEOUT; Simulator **Succeed (hold)**; Admin **Status query** | Applied once via confirmation service; RELEASED | A5-AC1 |
| V13 | No manual success | Inspect Admin UI and OpenAPI | No endpoint/button sets SUCCEEDED/HELD/RELEASED/REFUNDED | A5-AC6, FR-074 |
| V14 | Merchant isolation | In Swagger, authorize with Merchant Basic creds → create escrow for bound Seller → GET it → GET another client's / human-created reference → try human login with client creds | 201; 200 minimal status; 404; 401 | B1.API, U4.API |
| V15 | Policy snapshot | Admin publishes policy GOODS evidence required (v2) → create new GOODS escrow → older GOODS escrow still accepts text-only delivery | Old escrow snapshot v1, new v2 | A2-AC1, S2-AC3 |
| V16 | Audit immutability & secrets | Admin → Audit trail filter by escrow; DB: `UPDATE audit_logs …` | Ordered events, no secrets; UPDATE raises | A4, FR-081 |
| V17 | Lockout | 5 wrong passwords | 423 `ACCOUNT_LOCKED` for 15 minutes | FR-008, AS-23 |
| V18 | Never-answered instruction | Release with Simulator untouched; wait > `PROVIDER_RESULT_WAIT_SECONDS` | Attempt PENDING → UNKNOWN (audit `ATTEMPT_UNKNOWN`, actor SYSTEM); escrow stays RELEASE_PENDING | FR-026, AS-6 |
| V19 | Lost instruction → voided reference → one retry | Stop `mock-providers`; Admin initiates release decision (dispatch fails → UNKNOWN); start mock; after timeout + grace Admin **Status query** → NOT_FOUND → FAILED; Admin **Retry** with reason → **Succeed**; replay original instruction via mock control | One RELEASED payout; replayed original rejected `409 REFERENCE_VOIDED` | FR-032, A5-AC4 |

## 7. Automated concurrency smoke check

```bash
docker compose exec backend pytest tests/concurrency -q -k "release_vs_refund or double_funding or callback_vs_query"
```

Expected: 100 iterations each; zero escrows with more than one successful payout or funding
(spec SC-003).

## 8. Reset

```bash
docker compose down -v      # removes databases and evidence volume
```
