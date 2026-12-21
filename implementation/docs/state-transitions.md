# State Machines

The escrow table below is the implemented `TRANSITIONS` table in
`backend/app/modules/escrow/state_machine.py`. `tests/unit/test_state_machine.py` (T049)
checks every allowed pair and rejects every other (state, trigger) combination.

## 1. Escrow lifecycle

| # | From | Trigger | To | Who | Audit event |
|---|---|---|---|---|---|
| T1 | — | B1 / B1.API | AWAITING_SELLER | Buyer / Merchant client | ESCROW_CREATED |
| T2 | AWAITING_SELLER | S1 accept | AWAITING_FUNDING | Seller | TERMS_ACCEPTED |
| T3 | AWAITING_SELLER | S1 reject (reason) | CANCELLED | Seller | ESCROW_CANCELLED |
| T4 | AWAITING_SELLER | B2 cancel (reason) | CANCELLED | Buyer | ESCROW_CANCELLED |
| T5 | AWAITING_FUNDING | B2 cancel (reason) | CANCELLED | Buyer | ESCROW_CANCELLED |
| T6 | AWAITING_FUNDING | B3 fund | FUNDING_PENDING | Buyer | FUNDING_REQUESTED |
| T7 | FUNDING_PENDING | P1 SUCCEEDED | HELD | Provider | FUNDING_CONFIRMED |
| T8 | FUNDING_PENDING | P1 FAILED | AWAITING_FUNDING | Provider | FUNDING_FAILED |
| T9 | HELD | S2 record delivery | DELIVERED | Seller | DELIVERY_RECORDED |
| T10 | DELIVERED | B4 accept and release | RELEASE_PENDING | Buyer | RELEASE_REQUESTED |
| T11 | HELD, DELIVERED | U8 accept refund | REFUND_PENDING | Counterpart of proposer | REFUND_PROPOSAL_APPROVED |
| T12 | HELD, DELIVERED | A1 release decision | RELEASE_PENDING | Admin (DISPUTE_RESOLVE) | DISPUTE_RESOLVED |
| T13 | HELD, DELIVERED | A1 refund decision | REFUND_PENDING | Admin (DISPUTE_RESOLVE) | DISPUTE_RESOLVED |
| T14 | RELEASE_PENDING | P2 SUCCEEDED | RELEASED | Provider | RELEASE_CONFIRMED |
| T15 | REFUND_PENDING | P3 SUCCEEDED | REFUNDED | Provider | REFUND_CONFIRMED |

Rules that sit on top of the table:
- **Invalid pairs.** Any other (state, trigger) pair is rejected with 409 `INVALID_STATE`, and
  nothing changes.
- **Auditing.** Every transition increments `state_version` and writes exactly one
  `entity_type='escrow'` audit row in the same transaction; the race suite checks this.
- **Terminal states.** RELEASED, REFUNDED and CANCELLED are terminal.
- **Reserved payout.** RELEASE_PENDING and REFUND_PENDING mean a payout is reserved
  (`is_payout_reserved`). The opposite payout, new disputes and new refund proposals are then
  rejected with `PAYOUT_RESERVED`.
- **Failed payouts.** A FAILED release or refund leaves the escrow in its `*_PENDING` state.
  The direction is locked; the only way forward is an A5 retry.
- **Blocking conditions** (from `escrow/actions.py`, checked in this priority order):

  | Condition | Code | Blocks |
  |---|---|---|
  | Payout reserved | `PAYOUT_RESERVED` | Everything |
  | Dispute OPEN | `BLOCKED_BY_DISPUTE` | S2, B4, U7, U8 |
  | Refund proposal PENDING | `BLOCKED_BY_PROPOSAL` | S2, B4 |

## 2. Payment attempt

```text
PENDING ──(provider SUCCEEDED)──► SUCCEEDED   (final, immutable)
   │  ──(provider FAILED)──────► FAILED      (final, immutable)
   │  ──(dispatch timeout / no result after 120 s)──► UNKNOWN
UNKNOWN ──(SUCCEEDED / FAILED via callback or A5 status query)──► SUCCEEDED / FAILED
```

- **Single-row limits.** At most one PENDING/UNKNOWN attempt per escrow, one successful
  funding and one successful payout. These are partial unique indexes.
- **Final rows.** A final attempt can never change (trigger).
- **Retries.** A retry is a NEW attempt (`retry_of_attempt_id`, trigger `A5_RETRY`, reason
  required).

### Provider outcome matrix (`payments/confirmation.py`)

| Incoming result | Attempt PENDING/UNKNOWN | Attempt already final |
|---|---|---|
| Bad signature | UNAUTHENTICATED: recorded, hourly flag, never applied | same |
| Unknown reference | UNKNOWN_ATTEMPT: recorded and flagged | — |
| Same provider message id again | DUPLICATE | DUPLICATE |
| PENDING | NON_FINAL (timestamp only) | STALE_IGNORED |
| Field mismatch (amount, kind, provider, counterparty, source…) | MISMATCH: flagged, nothing applied | — |
| SUCCEEDED / FAILED matching | APPLIED (see escrow T7/T8/T14/T15) | same status → DUPLICATE; opposite → CONTRADICTION (flagged) |
| NOT_FOUND via callback | MISMATCH | — |
| NOT_FOUND via status query, within timeout + grace | NON_FINAL | DUPLICATE if FAILED |
| NOT_FOUND via status query, after timeout + grace | APPLIED as FAILED (the provider voided the reference) | — |
| SUCCEEDED for the wrong escrow state (e.g. after cancellation) | CONTRADICTION (flagged) | — |

## 3. Refund proposal

```text
PENDING ──withdraw (proposer)──► WITHDRAWN
PENDING ──reject (counterpart)──► REJECTED
PENDING ──accept (counterpart)──► APPROVED   (+ escrow T11, refund reserved)
PENDING ──dispute opened (U5)──► INVALIDATED
```

- **Limits.** At most one PENDING and one APPROVED proposal per escrow. There is no amount
  column; refunds are always full.
- **Final rows** are immutable (trigger).
- **No self-approval.** The proposer can't respond (403 `SELF_APPROVAL`, plus a CHECK
  constraint).
- **Re-proposing** after withdraw or reject is allowed.

## 4. Dispute

```text
(none) ──U5 open──► OPEN ──U6 evidence (revision + 1)──► OPEN ──A1 decision──► RESOLVED
```

- **One dispute** per escrow, ever.
- **Revisions.** Evidence opening proof is revision 1. Evidence is append-only, and new rows
  are refused once the dispute is RESOLVED (trigger).
- **The decision** names the revision the Admin reviewed. A stale revision gets 409
  `STALE_EVIDENCE_REVISION`.
- **One decision.** A dispute gets exactly one decision (RELEASE or REFUND, reason required),
  and a RESOLVED dispute is immutable.

## 5. Account

```text
register ──► PENDING_MFA_ENROLLMENT ──verify TOTP──► ACTIVE (simulated payout account created)
ACTIVE ──5 consecutive failed logins──► temporarily locked for 15 minutes (423 ACCOUNT_LOCKED)
DISABLED   (status exists in the schema and blocks login; the MVP has no command that sets it)
```

- **Admins** are pre-provisioned only, with the `seed-admin` CLI and TOTP; public
  registration never creates one.
- **Merchant clients** are not human accounts. They are ACTIVE/DISABLED with secret rotation,
  managed only through the operator CLI.
- **Sessions** have a 30-minute idle timeout and an 8-hour absolute limit, and a logout
  revokes the session on the server.
