# Database

PostgreSQL 16. Every integrity rule that money depends on is enforced **in the database as
well as in code**, so a code bug can't produce, for example, two successful payouts. Column
detail: [data-model.md](../specs/001-eps-mvp-escrow/data-model.md).

## 1. Databases

| Database | Used by |
|---|---|
| `eps` | EPS backend |
| `eps_test` | Backend test suite (rebuilt by tests that need real commits) |
| `eps_mock` | Simulated providers (tables created on first start) |
| `eps_mock_test` | Simulated-provider tests |

`docker/postgres-init/01-create-databases.sql` creates role `eps` and all four databases.

## 2. Migrations

| Revision | Tables |
|---|---|
| `0001_foundation` | `audit_logs`, `idempotency_records`, `notifications` |
| `0002_users` | `users`, `admin_permissions`, `payout_destinations` |
| `0003_auth` | `mfa_methods`, `login_challenges`, `sessions` |
| `0004_merchant` | `merchant_clients` |
| `0005_escrow_policy` | `policy_versions` (seeds v1: GOODS optional, SERVICES required), `escrows`, `escrow_terms`, `policy_snapshots` |
| `0006_payments` | `payment_attempts`, `provider_messages`, `reconciliation_flags` |
| `0007_delivery_refunds` | `deliveries`, `evidence_files`, `refund_proposals` |
| `0008_disputes` | `disputes`, `dispute_evidence`, `dispute_decisions` (+ the deferred FKs from 0007) |

### Workflow

```bash
cd backend
alembic revision --autogenerate -m "describe change"   # then REVIEW the file
alembic upgrade head
alembic downgrade -1 && alembic upgrade head           # prove reversibility
alembic check                                          # models and migrations must match
pytest tests/migrations -q                             # empty DB → head → base → head
```

Autogenerate doesn't detect triggers or partial-index predicates. Write those by hand in the
migration and mirror any indexes in the models so `alembic check` stays clean. In Docker the
backend entrypoint runs `alembic upgrade head` before starting the API.

## 3. Integrity backstops

### Partial unique indexes (the money invariants)

| Index | Guarantees |
|---|---|
| `uq_attempt_active_per_escrow` | At most one PENDING/UNKNOWN attempt per escrow |
| `uq_funding_success_per_escrow` | At most one successful funding |
| `uq_payout_success_per_escrow` | At most one successful release **or** refund |
| `uq_provider_ref` | A provider reference belongs to one attempt |
| `uq_provider_messages_provider_message_id` | A provider message is applied at most once |
| `uq_refund_proposals_pending_per_escrow`, `…_approved_per_escrow` | One pending and one approved proposal |
| `uq_disputes_escrow_id`, `uq_dispute_decisions_dispute_id`, `uq_dispute_evidence_dispute_revision` | One dispute ever, one decision, unique revisions |
| `uq_policy_versions_version` | Concurrent policy publishes from the same base can't both win |
| `uq_idempotency_records_actor_scope_key` | One stored result per (actor, operation, key) |

Constraint names map to stable problem codes through `register_constraint_codes`, so a
database-level rejection still produces a clear API error.

### CHECK constraints (examples)

- **Amounts:** `amount_vnd > 0` and currency `VND`.
- **Release provider:** release only via `BANK` (`ck_payment_attempts_release_via_bank`).
- **Retries:** a retry needs `retry_of_attempt_id` and a reason.
- **Final timestamps:** a final attempt has `finalized_at`, and only a final one does.
- **Refund responses:** no self-response on refund proposals.
- **Evidence files:** exactly one owner (a delivery or dispute evidence), ≤ 10 MB, allowed
  media types only.
- **Text fields:** non-empty reasons and explanations.

### Triggers (immutability)

| Trigger | Effect |
|---|---|
| `audit_logs_append_only`, `audit_logs_no_truncate` | Audit rows can't be updated, deleted or truncated |
| `payment_attempts_final_immutable` | SUCCEEDED/FAILED attempts never change |
| `refund_proposals_final_immutable` | Non-PENDING proposals never change |
| `disputes_guard` | No delete; identity fields fixed; revision never decreases; RESOLVED is final |
| `dispute_evidence_requires_open` | Evidence only while the dispute is OPEN |
| `deliveries_immutable`, `evidence_files_immutable`, `dispute_evidence_immutable`, `dispute_decisions_immutable` | Append-only records |
| `policy_versions_immutable`, `policy_snapshots_immutable`, `payout_destinations_immutable` | Captured values never change |
| `escrow_terms_guard` | Terms are fixed; only `locked_at` may be set, once |
| `notifications_immutable` | Only `read_at` may be set, once |

## 4. Audit event catalogue (`audit_logs.event_type`)

Every row records the actor type and id, the time, the correlation id (request id), and,
where relevant, the escrow, the entity, the previous/new state and the reason. `details` are
sanitized: secrets are never stored.

| Area | Events |
|---|---|
| Accounts and access | `ACCOUNT_REGISTERED`, `MFA_ENROLLED`, `LOGIN_SUCCEEDED`, `LOGIN_FAILED`, `ACCOUNT_LOCKED`, `LOGOUT`, `MFA_RESET`, `ADMIN_PROVISIONED`, `ACCESS_DENIED` |
| Merchant clients | `MERCHANT_PROVISIONED`, `MERCHANT_SECRET_ROTATED`, `MERCHANT_DISABLED` |
| Escrow transitions (one per transition, `entity_type='escrow'`) | `ESCROW_CREATED`, `TERMS_ACCEPTED`, `ESCROW_CANCELLED`, `FUNDING_REQUESTED`, `FUNDING_CONFIRMED`, `FUNDING_FAILED`, `DELIVERY_RECORDED`, `RELEASE_REQUESTED`, `REFUND_PROPOSAL_APPROVED`, `DISPUTE_RESOLVED`, `RELEASE_CONFIRMED`, `REFUND_CONFIRMED` |
| Payments | `FUNDING_ATTEMPT_CREATED`, `PAYOUT_RESERVED`, `ATTEMPT_DISPATCHED`, `ATTEMPT_UNKNOWN`, `PROVIDER_MESSAGE_RECEIVED`, `PROVIDER_MESSAGE_QUARANTINED`, `PAYOUT_FAILED`, `PAYOUT_RETRY_REQUESTED`, `RECONCILIATION_QUERIED` |
| Refund proposals | `REFUND_PROPOSED`, `REFUND_PROPOSAL_WITHDRAWN`, `REFUND_PROPOSAL_REJECTED`, `REFUND_PROPOSAL_INVALIDATED` |
| Disputes | `DISPUTE_OPENED`, `DISPUTE_EVIDENCE_ADDED` (decision: `DISPUTE_RESOLVED` above) |
| Administration | `POLICY_VERSION_PUBLISHED`, `ADMIN_VIEWED` (every Admin read, with filters, never result data) |

## 5. Locking and transactions

- **One command, one transaction.** Each state-changing command runs in a single transaction
  together with its idempotency record, audit rows and notifications.
- **Lock order** is always **escrow → payment_attempts → refund_proposals → disputes**
  (`SELECT … FOR UPDATE`), so commands can't deadlock. The provider confirmation service uses
  the same order (escrow, then attempt).
- **Re-check under the lock.** Guards are re-checked after the lock is taken. Under READ
  COMMITTED the second of two racing commands therefore sees the first one's committed result
  and fails cleanly. This is proven by `tests/concurrency/test_races.py`: 13 scenarios × 100
  iterations, zero invariant violations.
- **No transaction is open during network calls to providers.**
