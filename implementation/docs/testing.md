# Testing

All backend tests run against **real PostgreSQL** (`eps_test`, `eps_mock_test`). Nothing in
application code returns canned responses: payments go through real adapters to the
simulated-provider service.

## 1. One command

```bash
scripts/check.sh           # lint, migration drift, all backend suites + coverage gates, frontend
QUICK=1 scripts/check.sh   # same, race suite at 10 iterations instead of 100
```

The gate fails if overall backend coverage drops below 80 % or any of `escrow`, `payments`,
`refunds` or `disputes` drops below 90 %.

## 2. Suites

| Suite | Location | What it proves |
|---|---|---|
| Unit | `backend/tests/unit` | State machine table, eligibility predicates, architecture rules, validation, signing, MFA, sanitizer |
| Integration | `backend/tests/integration` | Constraints and triggers, services, locking, idempotency core, operator CLI (in-process **and** as a fresh process) |
| API | `backend/tests/api` | Every use case's acceptance criteria over HTTP, plus: authorization matrix, idempotency on every keyed endpoint, security hardening, OpenAPI contract |
| Payments | `backend/tests/payments` | Confirmation matrix, crash recovery, live simulated providers, failure scenarios end to end |
| Concurrency | `backend/tests/concurrency` (`-m concurrency`) | 13 race scenarios × 100 iterations with real threads and commits |
| End to end | `backend/tests/e2e` | Quickstart V1, V7, V10, V11, V14, V15 through the API with real TOTP and live providers |
| Migrations | `backend/tests/migrations` | Empty DB → head → base → head |
| Performance | `backend/tests/perf` (`EPS_RUN_PERF=1`) | p95 latency under load (SC-007) |
| Frontend | `frontend/src/**/*.test.tsx` | Guards, components, every page, Simulator console, cross-cutting rules (Vitest + RTL + MSW) |
| Quickstart | `scripts/run_quickstart.py` | V1–V19 against a running stack; see [quickstart-results.md](../specs/001-eps-mvp-escrow/quickstart-results.md) |

```bash
cd backend
pytest -q                                   # everything except perf
pytest -m concurrency -q                    # race suite (EPS_RACE_ITERATIONS=100 by default)
EPS_RUN_PERF=1 pytest tests/perf -s         # starts its own uvicorn process; ~75 s
cd ../frontend && npx tsc -b --noEmit && npx vitest run
```

## 3. Results (2026-11-25)

| Measure | Result |
|---|---|
| Backend tests | **979 passed**, 1 skipped (perf, opt-in) |
| Backend coverage | **99 %** overall; `escrow`, `payments`, `refunds`, `disputes` each ≥ 90 % (gate) |
| Frontend tests | **93 passed** (20 files); typecheck clean; production build OK |
| Concurrency (SC-003) | 13 scenarios × 100 iterations = **1,300 races, 0 invariant violations**: ≤ 1 active attempt, ≤ 1 successful funding, ≤ 1 successful payout, state consistent with attempts, one audit row per transition |
| Authorization (SC-006) | 43 protected route/method pairs × 9 caller types = 387 cells, every cell as expected; any new unclassified route fails the test |
| Performance (SC-007) | 1,000 seeded escrows, 20 concurrent clients, 60 s, 2,600 requests, 0 errors: **p95 0.77 s** overall (list 0.80 s, detail 0.36 s, create 0.42 s) against the ≤ 2 s target, one uvicorn worker ([raw](perf/p95-latest.json)) |
| Quickstart | **V1–V19 all PASS** against the live native stack |

## 4. Requirement → test map

API test files are in `backend/tests/api/` unless another folder is given.

| FR | Requirement (short) | Tests |
|---|---|---|
| FR-001 | Register only after MFA enrolment | `test_auth_register.py` |
| FR-002 | Password + MFA for every human, incl. Admin | `test_auth_login_logout.py`, `integration/test_admin_seed_login.py`, `test_security_hardening.py` (TOTP replay) |
| FR-003 | Logout invalidates the session | `test_auth_login_logout.py` |
| FR-004 | Registration can't grant Admin/Merchant | `test_auth_register.py` |
| FR-005 | Separate Merchant credentials | `test_merchant_auth.py`, `test_merchant_api.py`, `integration/test_cli_merchant_management.py` |
| FR-006 | Role, participation and ownership checks | `test_authorization_matrix.py`, `unit/test_authorization_deps.py`, `integration/test_authorization_helpers.py` |
| FR-007 | One simulated payout destination per account | `integration/test_users_service.py`, `integration/test_users_constraints.py` |
| FR-008 | Password length; lockout | `unit/test_passwords.py`, `test_auth_login_logout.py`, quickstart V17 |
| FR-010 | Exactly the defined states and transitions | `unit/test_state_machine.py`, `concurrency/test_races.py` |
| FR-011 | Escrow creation rules | `test_escrow_create.py`, `integration/test_escrow_service_validation.py`, `integration/test_escrow_constraints.py` |
| FR-012 | Seller acceptance before funding; terms locked | `test_seller_response.py`, `test_fund.py` |
| FR-013 | Buyer cancellation only before funding | `test_cancel.py`, `test_cancel_after_funding.py`, `concurrency/test_races.py` (B2∥B3) |
| FR-014 | S2 sets DELIVERED only | `test_delivery.py` |
| FR-015 | B4 preconditions | `test_release.py` |
| FR-016 | Counterpart notifications | `test_notifications.py`, `integration/test_notifications_service.py` |
| FR-020 | One funding attempt per B3 | `test_fund.py`, `concurrency/test_races.py` (B3∥B3) |
| FR-021 | Only matched, authenticated results apply | `payments/test_confirmation_matrix.py` |
| FR-022 | Release only via Bank to the Seller destination | `payments/test_release_refund_execution.py`, `test_release.py`, `e2e/test_workflows.py` (V1) |
| FR-023 | Refund only to the original source | `test_refund_response.py`, `payments/test_release_refund_execution.py`, `e2e/test_workflows.py` (V7) |
| FR-024 | Who may initiate payouts | `test_release.py`, `test_refund_response.py`, `test_dispute_decision.py`, `test_authorization_matrix.py` |
| FR-025 | Reservation committed before the provider call | `payments/test_crash_recovery.py` |
| FR-026 | Timeout/ambiguity → UNKNOWN, never FAILED | `payments/test_provider_integration.py`, `payments/test_failure_scenarios_e2e.py`, `concurrency/test_races.py` (sweeper) |
| FR-027 | Retry only after confirmed FAILED | `test_reconciliation.py`, `payments/test_failure_scenarios_e2e.py` |
| FR-028 | Idempotency everywhere | `test_idempotency_all_endpoints.py`, `integration/test_idempotency_core.py`, `concurrency/test_races.py` (same key) |
| FR-029 | No opposite payout once reserved | `test_refund_response.py`, `test_dispute_open.py`, `test_dispute_decision.py`, `concurrency/test_races.py` |
| FR-030 | Bad provider results quarantined and flagged | `payments/test_confirmation_matrix.py`, `payments/test_provider_integration.py`, `payments/test_failure_scenarios_e2e.py` |
| FR-031 | Simulator produces every outcome | `payments/test_mock_providers.py`, `frontend/src/simulator/simulator.test.tsx` |
| FR-032 | NOT_FOUND only via query after grace; reference voided | `test_reconciliation.py`, `payments/test_reconciliation_live.py`, `concurrency/test_races.py` |
| FR-040 | Refund proposal rules | `test_refund_proposals.py` |
| FR-041 | Withdraw by proposer; respond by counterpart | `test_refund_proposals.py`, `test_refund_response.py` |
| FR-042 | Pending proposal blocks S2/B4 | `test_refund_proposals.py`, `unit/test_allowed_actions.py` |
| FR-043 | Acceptance is atomic | `test_refund_response.py`, `concurrency/test_races.py` (U8∥U5∥B4) |
| FR-050 | Who and when may open a dispute | `test_dispute_open.py` |
| FR-051 | Dispute invalidates the pending proposal atomically | `test_dispute_open.py`, `concurrency/test_races.py` |
| FR-052 | Append-only, revisioned evidence | `test_dispute_evidence.py`, `integration/test_dispute_constraints.py`, `concurrency/test_races.py` (U6∥A1) |
| FR-053 | Single reasoned full decision on the latest revision | `test_dispute_decision.py`, `e2e/test_workflows.py` (V10) |
| FR-054 | Direction locked after the decision | `test_dispute_decision.py`, `e2e/test_workflows.py` (V11) |
| FR-060 | Merchant: bound Seller and own escrows only | `test_merchant_api.py`, `test_authorization_matrix.py` |
| FR-061 | Minimal Merchant responses | `test_merchant_api.py`, `test_authorization_matrix.py` |
| FR-062 | Merchant polling is read-only | `test_merchant_api.py` |
| FR-070 | Policy: two flags, reason, versioned, stale edits rejected | `test_policy.py`, `integration/test_policy_snapshot.py`, `e2e/test_workflows.py` (V15) |
| FR-071 | Analytics | `test_analytics.py` |
| FR-072 | Read-only, filterable audit trail without secrets | `test_audit_trail.py` |
| FR-073 | Reconciliation via the confirmation service | `test_reconciliation.py`, `payments/test_reconciliation_live.py`, `concurrency/test_races.py` (callback∥query) |
| FR-074 | No manual success anywhere | `test_reconciliation.py` (route scan), `frontend/src/features/admin/reconciliation.test.tsx`, quickstart V13 |
| FR-075 | Per-use-case Admin permission | `test_authorization_matrix.py`, `test_dispute_decision.py`, `test_policy.py`, `test_analytics.py`, `test_audit_trail.py` |
| FR-080 | Whole VND only | `test_escrow_create.py`, `test_merchant_api.py`, `frontend/src/components/components.test.tsx` |
| FR-081 | Audited events | `integration/test_audit_append_only.py`, `test_audit_trail.py`, `concurrency/test_races.py` (one row per transition) |
| FR-082 | State and audit commit atomically; races safe | `concurrency/test_races.py`, `integration/test_locking.py` |
| FR-083 | Durable pending state across restarts | `payments/test_crash_recovery.py` |
| FR-084 | Secrets never logged or shown | `test_security_hardening.py`, `unit/test_audit_sanitizer.py`, `test_audit_trail.py` |
| FR-085 | Everything labelled simulated | `test_analytics.py`, `test_merchant_api.py`, `frontend/src/layouts/guards.test.tsx` (banner) |
| FR-086 | Evidence: text plus optional files | `test_delivery.py`, `test_dispute_evidence.py` |
| FR-087 | Backend file validation (type by content, size, count) | `unit/test_evidence_validation.py`, `unit/test_evidence_storage.py`, `test_delivery.py` |
| FR-088 | Immutable attachments; restricted download | `test_file_download.py`, `integration/test_evidence_constraints.py`, `test_authorization_matrix.py` |
