# Feature Specification: EPS MVP — Academic Escrow Payment Simulation

**Feature Branch**: `001-eps-mvp-escrow`

**Created**: 2026-11-23

**Status**: Draft

**Input**: User description: "Create a comprehensive functional specification for the EPS MVP:
actors (Guest, Buyer, Seller, Admin, Merchant/Marketplace, Partner Bank Mock, Payment Gateway
Mock); all use cases U1–U8, B1–B4, S1–S2, A1–A5, P1–P3, B1.API, U4.API with original
identifiers; escrow lifecycle states and transitions distinguished from payment attempt,
refund proposal and dispute states; payment, dispute, refund proposal, merchant API and
administration rules; testable acceptance criteria per use case; scope control; flag
requirements not determinable from docs/EPS_Report.pdf."

**Authoritative source**: `docs/EPS_Report.pdf` (Chapter 3: §3.1 use case diagrams, §3.2 use
case details, §3.3 activity diagrams, §3.4 sequence diagrams, §3.5 non-functional
requirements). Use case codes are preserved exactly. Report references are cited as
`[R §x.y]`. Statements the report does not determine are marked **[UNDETERMINED]** and
collected in [§ Undetermined Requirements](#undetermined-requirements); they are not
silently decided.

## Clarifications

### Session 2026-11-23

- Q: How does a Seller's simulated payout destination come to exist? → A: A simulated bank
  account is auto-generated for each ordinary account at activation (FR-007).
- Q: What form does delivery and dispute evidence take? → A: Text plus file attachments with
  type and size limits (FR-086–FR-088, AS-9).
- Q: Should Admin powers be one all-or-nothing role or separate permissions per Admin
  function? → A: Named permissions per Admin account (dispute resolution, policy, analytics,
  audit, reconciliation); seeded Admins receive all; each A-use case checks its own
  permission (ACT-5, FR-075).
- Q: Which MFA method do human logins use, and how is a pre-provisioned Admin enrolled? →
  A: Authenticator-app time-based one-time codes with QR enrollment; seeded Admins receive
  their secret from the setup step; no recovery codes in the MVP (FR-002, AS-8).
- Q: How do testers make the simulated Bank and Gateway return each outcome? → A: A separate
  mock-provider control panel (outside the EPS interface) lists pending attempts; per attempt
  a tester picks succeed, fail, stay pending, never answer, send late, or send twice (FR-031).
- Q: May an Admin account also act as Buyer or Seller? → A: No; Admin accounts cannot create,
  accept, fund or join any escrow (ACT-6, FR-011, B1-AC3).
- Q: Are review findings F1–F12 approved as recorded assumptions? → A: Accepted all
  (AS-10 – AS-21; integrated in §3.3, FR-008, FR-011, FR-015, FR-023, FR-028, FR-040, FR-052,
  FR-053, FR-060, FR-073, FR-081, FR-086).
- Q: (Analysis C1) May a provider "instruction not found" answer count as a confirmed failure?
  → A: Yes, only with safeguards: the provider permanently voids that reference after
  answering, and the attempt must be older than the dispatch timeout plus a grace period
  (FR-032, AS-22).
- Q: (Analysis C2) Are Admin read actions audited? → A: Yes; every Admin endpoint, including
  reads, records `ADMIN_VIEWED` (FR-081, AS-19).
- Q: (Analysis H2) What happens when a provider accepts an instruction but never sends a
  result? → A: After the configurable result-wait period the attempt is marked `UNKNOWN`
  automatically (FR-026, AS-6).
- Q: (Analysis M1–M5, L1–L9) Are the remaining consistency fixes approved? → A: Yes:
  repeated cancellation returns the cancelled result regardless of reference (B2-AC3); lost
  MFA reset by operator command (FR-002); FR-024 cross-reference; analytics period by
  creation time (FR-071); evidence download limited to Admins with `DISPUTE_RESOLVE`
  (FR-088); 423 lockout disclosure accepted (AS-23).
- Q: (Analysis H5) What is a "reserved payout"? → A: The escrow is in `RELEASE_PENDING` or
  `REFUND_PENDING`, regardless of whether an attempt is currently active (§3.2).

---

## 1. Scope

### 1.1 In scope

An academic, simulated escrow service for GOODS and SERVICES in which each escrow has exactly
one Buyer, one distinct Seller and one full whole-VND amount, funded through a simulated
Partner Bank or Payment Gateway, held, then fully released to the Seller or fully refunded to
the original funding source [R §3.1].

### 1.2 Out of scope (MUST NOT be built)

Real money, real bank accounts or gateways, real KYC/AML, cross-border or multi-currency
handling and FX, partial payments, partial refunds, split dispute outcomes, milestone
payments, automatic or time-based release, dispute appeals, fees/commissions, editing of
accepted escrow terms, and Merchant refund/dispute/consent authority [R §3.1, SD A1, SD A2,
SD B1.API, §3.5].

---

## 2. Actors

| Actor | Kind | Authentication | Capabilities [R §3.1] |
|---|---|---|---|
| Guest | Unauthenticated human | none | U1 Register |
| Buyer | Transaction role of an ordinary account | Human login + MFA (U2) | U3–U8, B1–B4 |
| Seller | Transaction role of an ordinary account | Human login + MFA (U2) | U3–U8, S1–S2 |
| Admin | Pre-provisioned privileged account | Human login + MFA (U2) | U2, U3, A1–A5 |
| Merchant/Marketplace | Machine client | Separate client credentials; never human login | B1.API, U4.API for its own escrows only |
| Partner Bank (Mock) | Simulated external provider | Authenticated provider messages | Funding (P1), all releases (P2), refunds of Bank-funded escrows (P3) |
| Payment Gateway (Mock) | Simulated external provider | Authenticated provider messages | Funding (P1), refunds of Gateway-funded escrows (P3) |

- **ACT-1**: Buyer and Seller are roles per escrow, not account types. The same ordinary
  account MAY be Buyer in one escrow and Seller in another, but never both in the same escrow.
- **ACT-2**: Admin accounts MUST be pre-provisioned; public registration MUST NOT create or
  grant Admin or Merchant privileges.
- **ACT-3**: A Merchant client MUST be pre-provisioned with a binding to exactly one Seller
  account ("bound Seller") [SD B1.API].
- **ACT-5**: Admin authority is expressed as named permissions held by each Admin account:
  `DISPUTE_RESOLVE` (A1), `POLICY_MANAGE` (A2), `ANALYTICS_VIEW` (A3), `AUDIT_VIEW` (A4),
  `RECONCILE` (A5). Seeded Admin accounts receive all five. The report requires "policy",
  "analytics" and "audit" permissions [R A2, A3, A4]; the dispute and reconciliation
  permissions and the permission names are accepted assumptions.
- **ACT-6**: Admin accounts MUST NOT be Buyer or Seller of any escrow (accepted 2026-11-23;
  the report is silent — conflict-of-interest rule).
- **ACT-4**: Provider mocks are external actors. EPS MUST NOT treat any human (including
  Admin) action as a provider confirmation.

---

## 3. State Models

Four independent state models exist. Escrow states describe the agreement and where the
money stands; the others are separate records linked to an escrow. A dispute or refund
proposal is **not** an escrow state.

### 3.1 Escrow states

| State | Meaning | Terminal |
|---|---|---|
| `AWAITING_SELLER` | Created; awaiting Seller acceptance of terms | no |
| `AWAITING_FUNDING` | Terms accepted and locked; Buyer may fund | no |
| `FUNDING_PENDING` | One funding attempt is active; outcome not yet confirmed | no |
| `HELD` | Provider-confirmed full receipt; funds held | no |
| `DELIVERED` | Seller recorded delivery/completion; funds still held | no |
| `RELEASE_PENDING` | Full release decided and reserved; awaiting Bank confirmation | no |
| `REFUND_PENDING` | Full refund decided and reserved; awaiting original-provider confirmation | no |
| `RELEASED` | Bank confirmed full payment to Seller | yes |
| `REFUNDED` | Original provider confirmed full refund to original source | yes |
| `CANCELLED` | Cancelled before any money was received | yes |

### 3.2 Escrow transition table

Every transition is validated by the backend against current persisted state, actor role
and actor relationship to the escrow. "Blocking conditions" means: a PENDING refund
proposal, an OPEN dispute, or a reserved payout.

**Reserved payout** ≡ the escrow state is `RELEASE_PENDING` or `REFUND_PENDING`. It stays
reserved after a confirmed payout failure (no attempt active) until `RELEASED`/`REFUNDED`.
Guards MUST test the escrow state, not merely the presence of an active attempt.

| # | From → To | Trigger | Authorized actor | Additional guards | Required evidence / data | Audit event |
|---|---|---|---|---|---|---|
| T1 | ∅ → `AWAITING_SELLER` | B1 / B1.API | Buyer (MFA) / Merchant client | Buyer ≠ Seller, both existing active accounts; type GOODS or SERVICES; amount integer VND > 0; deliverable + acceptance criteria present; for B1.API Seller = bound Seller | Terms; current policy snapshot; Seller destination captured | `ESCROW_CREATED` |
| T2 | `AWAITING_SELLER` → `AWAITING_FUNDING` | S1 accept | Escrow's Seller | State still `AWAITING_SELLER` | — | `TERMS_ACCEPTED` (terms locked) |
| T3 | `AWAITING_SELLER` → `CANCELLED` | S1 reject | Escrow's Seller | State still `AWAITING_SELLER` | Rejection reason | `ESCROW_CANCELLED` (reason `SELLER_REJECTED`) |
| T4 | `AWAITING_SELLER` → `CANCELLED` | B2 | Escrow's Buyer | No funding attempt exists | Cancellation reason | `ESCROW_CANCELLED` (reason `BUYER_CANCELLED`) |
| T5 | `AWAITING_FUNDING` → `CANCELLED` | B2 | Escrow's Buyer | No attempt PENDING/UNKNOWN; no receipt ever confirmed | Cancellation reason | `ESCROW_CANCELLED` |
| T6 | `AWAITING_FUNDING` → `FUNDING_PENDING` | B3 | Escrow's Buyer | No unresolved funding attempt; Buyer confirms terms; chooses Bank or Gateway | Full amount; chosen provider | `FUNDING_ATTEMPT_CREATED` |
| T7 | `FUNDING_PENDING` → `HELD` | P1 (callback or A5 query result) | Provider mock (authenticated) | Matches escrow, operation, attempt, full amount, VND; attempt not final | Provider reference | `FUNDING_CONFIRMED` (original source retained) |
| T8 | `FUNDING_PENDING` → `AWAITING_FUNDING` | P1 (callback or A5 query result) | Provider mock (authenticated) | Confirmed FAILED with no receipt; no prior success | Provider reference | `FUNDING_FAILED` |
| T9 | `HELD` → `DELIVERED` | S2 | Escrow's Seller | No blocking conditions; captured evidence policy satisfied | Delivery/completion info; evidence when policy requires | `DELIVERY_RECORDED` |
| T10 | `DELIVERED` → `RELEASE_PENDING` | B4 → P2 | Escrow's Buyer | No blocking conditions; captured evidence policy satisfied | Buyer acceptance | `RELEASE_REQUESTED` + `PAYOUT_RESERVED` |
| T11 | `HELD`/`DELIVERED` → `REFUND_PENDING` | U8 accept → P3 | Counterpart of the proposer | Proposal PENDING; no OPEN dispute; no reserved payout | — | `REFUND_PROPOSAL_APPROVED` + `PAYOUT_RESERVED` |
| T12 | `HELD`/`DELIVERED` → `RELEASE_PENDING` | A1 release → P2 | Admin | Dispute OPEN; latest evidence revision reviewed; no reserved payout | Non-empty reason | `DISPUTE_RESOLVED` + `PAYOUT_RESERVED` |
| T13 | `HELD`/`DELIVERED` → `REFUND_PENDING` | A1 refund → P3 | Admin | As T12 | Non-empty reason | `DISPUTE_RESOLVED` + `PAYOUT_RESERVED` |
| T14 | `RELEASE_PENDING` → `RELEASED` | P2 (callback or A5 query result) | Partner Bank mock | Matches attempt, amount, VND, Seller destination | Provider reference | `RELEASE_CONFIRMED` |
| T15 | `REFUND_PENDING` → `REFUNDED` | P3 (callback or A5 query result) | Original provider mock | Matches attempt, amount, VND, original source | Provider reference | `REFUND_CONFIRMED` |

**Non-transitions (state unchanged, recorded in the attempt and audit):**

- Provider result PENDING/UNKNOWN or timeout in any `*_PENDING` state → stays in that state;
  query-only via A5.
- Confirmed payout FAILED (no money moved) → escrow stays `RELEASE_PENDING`/`REFUND_PENDING`;
  the payout direction and reservation stay locked; only an A5 same-direction retry is
  possible.
- Opening a dispute (U5), submitting evidence (U6), proposing/withdrawing/rejecting a refund
  (U7/U8 reject) do not change escrow state.

**Invalid transitions (MUST be rejected with no state change):** any transition not in the
table, including: any change out of a terminal state; `AWAITING_SELLER` → funding;
`FUNDING_PENDING` → `CANCELLED`; `HELD` → `RELEASE_PENDING` by Buyer (delivery required);
any human or Admin action → `HELD`/`RELEASED`/`REFUNDED`; `RELEASE_PENDING` ↔
`REFUND_PENDING`; `DELIVERED` → `HELD`; release or refund of a partial amount.

**Repeated requests:** an identical repeated request (same operation reference and same
content) MUST return the originally recorded result without a second effect. Reusing an
operation reference with different content MUST be rejected as a conflict. A different
request arriving after a competing transition committed MUST be rejected as stale.

### 3.3 Payment attempt states

A payment attempt records one instruction to one provider. Kinds: `FUNDING`, `RELEASE`,
`REFUND`. Provider: `BANK` or `GATEWAY` (`RELEASE` is always `BANK`; `REFUND` always uses the
escrow's original funding provider).

| State | Meaning | Final |
|---|---|---|
| `PENDING` | Instruction created/dispatched; no result yet | no |
| `UNKNOWN` | Timeout or ambiguous dispatch/result; money movement unknown | no |
| `SUCCEEDED` | Provider-confirmed money movement | yes |
| `FAILED` | Provider-confirmed failure proving no money moved | yes |

- `PENDING` and `UNKNOWN` both mean "outcome not known"; they differ only in cause. A
  provider answer of "still processing" keeps `PENDING`; a timeout or ambiguous
  dispatch/result sets `UNKNOWN` (AS-11).
- PENDING → UNKNOWN on dispatch timeout/ambiguity, or when no result has arrived within the
  result-wait period (AS-6); PENDING/UNKNOWN → SUCCEEDED or FAILED only on an authenticated,
  matched provider result (callback or A5 status query).
- A provider status answer `NOT_FOUND` counts as FAILED (no money moved) only under FR-032;
  otherwise the attempt stays unresolved.
- A timeout MUST NOT be treated as FAILED [R B3 postcondition, SD B3, SD P2].
- A final attempt never changes again. A contradictory later result (e.g. SUCCEEDED after
  FAILED) MUST be quarantined, audited and flagged for reconciliation, never applied
  [SD P1].
- A retry (A5, payouts only) creates a **new linked attempt** with the same kind, amount,
  provider direction and beneficiary/source; the original attempt is unchanged.
- At most one non-final attempt per escrow at any time.

### 3.4 Refund proposal states

| State | Meaning | Final |
|---|---|---|
| `PENDING` | Proposed by Buyer or Seller; awaiting counterpart | no |
| `WITHDRAWN` | Withdrawn by the proposer before a response | yes |
| `REJECTED` | Rejected by the counterpart | yes |
| `APPROVED` | Accepted by the counterpart; refund reserved (escrow → `REFUND_PENDING`) | yes |
| `INVALIDATED` | Invalidated by a dispute opening | yes |

At most one `PENDING` proposal per escrow. While `PENDING`, S2 and B4 are blocked; funds stay
held. Withdrawal or rejection restores otherwise eligible actions and never reverts a
recorded delivery [R U7, SD U7].

### 3.5 Dispute states

| State | Meaning |
|---|---|
| `OPEN` | Opened by Buyer or Seller; evidence accepted; ordinary release, delivery recording and refund proposals blocked |
| `RESOLVED` | Admin final decision (full release or full refund) recorded; evidence closed |

At most one dispute per escrow, ever [R U5 precondition]. Each evidence append increments the
dispute's **evidence revision**.

### 3.6 Account states

`PENDING_MFA_ENROLLMENT` (inactive, cannot log in) → `ACTIVE` [R Fig 3.7].

---

## User Scenarios & Testing *(mandatory)*

User stories are ordered by priority. Acceptance criteria are written per use case and
numbered `<UC>-AC<n>` so that each can be traced to a test. Unless stated otherwise,
"rejected" means: request denied with an explanatory error, no state change, no money
instruction, and (for authenticated callers) an audit record of the rejection where
security-relevant.

### User Story 1 — Account access (Priority: P1)

A Guest registers an ordinary account with MFA enrollment, logs in with MFA, and logs out.
Admins log in with the same MFA flow using a pre-provisioned account.

**Why this priority**: Every escrow action requires an authenticated, MFA-verified identity.

**Independent Test**: Register, enroll MFA, log in, access a protected page, log out, and
confirm the old session is unusable.

**U1 — Register** [R U1, Fig 3.7, SD U1]

1. **U1-AC1** Given a Guest with an unused login identifier, When they submit valid details
   and password, Then MFA enrollment starts and the account stays inactive.
2. **U1-AC2** Given enrollment started, When the Guest completes a valid MFA enrollment
   challenge, Then an ordinary ACTIVE account is created, the event is audited, and the
   Guest is directed to Login (no session is created). A simulated payout destination is
   generated for the account at the same time (FR-007).
3. **U1-AC3 (invalid input)** Given missing or malformed details, Then registration is
   rejected and no account is activated.
4. **U1-AC4 (duplicate)** Given the identifier is already registered, Then registration is
   rejected without revealing account details beyond "unavailable".
5. **U1-AC5 (privilege)** Given a registration request that asks for Admin or Merchant
   privileges, Then it is rejected; public registration only ever creates ordinary accounts.
6. **U1-AC6 (failed MFA)** Given an invalid or expired enrollment proof, Then the account
   stays inactive and enrollment may be restarted.
7. **U1-AC7 (concurrent)** Given two concurrent registrations for the same identifier, Then
   at most one account is activated.

**U2 — Login with MFA** [R U2, Fig 3.8, SD U2]

1. **U2-AC1** Given an ACTIVE ordinary or pre-provisioned Admin account, When valid
   credentials and a valid MFA response are submitted, Then a role-scoped session is created
   and a login event is audited without secrets.
2. **U2-AC2 (invalid credentials)** Given wrong credentials, unknown or inactive account,
   Then no MFA challenge is issued and no session is created; the error does not reveal
   which part failed. (Accepted trade-off, AS-23: a locked account answers `ACCOUNT_LOCKED`,
   which reveals that the identifier exists.)
3. **U2-AC3 (invalid MFA)** Given an invalid, expired or replayed MFA response, Then no
   session is created.
4. **U2-AC4 (Merchant credential)** Given Merchant client credentials submitted to human
   login, Then login is rejected.

**U3 — Logout** [R U3, Fig 3.9, SD U3]

1. **U3-AC1** Given an active session, When the user logs out, Then the server session is
   invalidated, the event is audited, and any reuse of it is denied.
2. **U3-AC2 (repeat/expired)** Given an already expired or invalidated session, When logout
   is requested, Then the same logged-out result is returned.
3. **U3-AC3** Given funding or payout requests accepted before logout, Then they continue
   unaffected by the logout.

---

### User Story 2 — Create, accept and fund an escrow (Priority: P1)

A Buyer creates an escrow naming a distinct Seller; the Seller accepts the terms; the Buyer
funds the full amount through the Bank or Gateway mock; only a confirmed provider result
moves the escrow to HELD.

**Why this priority**: This is the core trust mechanism — money is held only after a
verified receipt.

**Independent Test**: Create → accept → fund with a mock configured to succeed; verify HELD.
Repeat with mock configured to fail, to time out, and to send duplicate/late callbacks.

**B1 — Create Escrow** [R B1, Fig 3.15, SD B1]

1. **B1-AC1** Given an authenticated Buyer and a distinct existing Seller, When the Buyer
   submits Seller, type GOODS/SERVICES, a whole VND amount > 0, deliverable and acceptance
   criteria, Then the escrow is saved as `AWAITING_SELLER` with the current policy snapshot
   and Seller destination, the Seller is notified, and `ESCROW_CREATED` is audited.
2. **B1-AC2 (invalid input)** Given amount ≤ 0, non-integer amount, missing deliverable or
   criteria, or an unsupported type, Then creation is rejected.
3. **B1-AC3 (self-trade / Admin)** Given Seller = Buyer, or either party is an Admin
   account, Then creation is rejected.
4. **B1-AC4 (unknown Seller)** Given a Seller that is not an existing active account, Then
   creation is rejected.
5. **B1-AC5 (duplicate)** Given a repeat with the same operation reference and identical
   terms, Then the existing escrow is returned and no duplicate is created.
6. **B1-AC6 (conflicting reuse)** Given the same operation reference with changed terms,
   Then creation is rejected.
7. **B1-AC7** Given a created escrow, Then funding is unavailable until S1 acceptance.

**S1 — Accept/Reject Escrow Terms** [R S1, Fig 3.19, SD S1]

1. **S1-AC1** Given `AWAITING_SELLER` and the caller is its Seller, When the Seller accepts,
   Then terms are locked and the escrow becomes `AWAITING_FUNDING`; audited.
2. **S1-AC2** When the Seller rejects with a reason, Then the escrow becomes `CANCELLED`
   (`SELLER_REJECTED`); audited.
3. **S1-AC3 (unauthorized)** Given the caller is not the escrow's Seller, Then rejected
   without disclosing the escrow.
4. **S1-AC4 (invalid state)** Given the escrow is no longer `AWAITING_SELLER` (e.g. Buyer
   cancelled), Then the response is rejected as stale.
5. **S1-AC5 (duplicate)** Given a repeated identical response, Then the original result is
   returned; an opposite response after a recorded one is rejected.
6. **S1-AC6** Given accepted terms, Then no actor can edit them; correction requires
   eligible cancellation and new creation.

**B3 — Fund Escrow** and **P1 — Confirm Funding** [R B3, P1, Figs 3.17, 3.26, SD B3, SD P1]

1. **B3-AC1** Given `AWAITING_FUNDING` with no unresolved attempt, When the Buyer confirms the
   terms and chooses Bank or Gateway, Then one `FUNDING` attempt (PENDING) with a unique
   reference is created, the escrow becomes `FUNDING_PENDING`, and the full VND amount is
   instructed to the chosen mock.
2. **B3-AC2 (unauthorized)** Given the caller is not the Buyer, Then rejected.
3. **B3-AC3 (invalid state)** Given `AWAITING_SELLER`, `CANCELLED`, `HELD` or later, or an
   unresolved prior attempt, Then rejected; no new attempt.
4. **B3-AC4 (duplicate)** Given a repeated identical funding request, Then the existing
   attempt/result is returned; no second attempt.
5. **B3-AC5 (concurrent)** Given two concurrent funding requests, Then exactly one attempt is
   created.
6. **B3-AC6** Given a browser redirect or button click claiming payment, Then the escrow is
   not moved to `HELD`.
7. **P1-AC1 (success)** Given an authenticated provider result SUCCEEDED matching escrow,
   operation, attempt, full amount and VND for a PENDING/UNKNOWN attempt, Then the attempt
   becomes SUCCEEDED, the escrow becomes `HELD` exactly once, the original funding source is
   retained, and `FUNDING_CONFIRMED` is audited — all atomically.
8. **P1-AC2 (confirmed failure)** Given a matched FAILED result proving no receipt and no
   prior success, Then the attempt becomes FAILED and the escrow returns to
   `AWAITING_FUNDING`; only the Buyer may fund again (new attempt) or cancel.
9. **P1-AC3 (timeout)** Given no result within the provider wait period or an ambiguous
   dispatch, Then the attempt becomes UNKNOWN, the escrow stays `FUNDING_PENDING`, and
   neither a new funding attempt nor cancellation is allowed; only A5 status query.
10. **P1-AC4 (late callback)** Given an UNKNOWN attempt, When a matching SUCCEEDED callback
    arrives later, Then it is applied once (escrow → `HELD`).
11. **P1-AC5 (duplicate callback)** Given a result already applied, When the same result
    arrives again, Then it is acknowledged with the stored result and no second credit
    occurs.
12. **P1-AC6 (mismatch)** Given a result with wrong amount, currency, escrow, attempt or an
    unauthenticated sender, Then it is rejected, quarantined, audited and flagged for
    reconciliation; state is unchanged.
13. **P1-AC7 (contradiction)** Given a final FAILED attempt or a `CANCELLED` escrow, When a
    SUCCEEDED result arrives, Then it is quarantined and flagged; the escrow is not reopened
    and nothing is credited. See [UQ-7].
14. **P1-AC8 (stale non-final)** Given an attempt already SUCCEEDED, When a PENDING/UNKNOWN
    result arrives, Then it is ignored.
15. **P1-AC9 (race)** Given a callback and an A5 query result for the same attempt arriving
    concurrently, Then exactly one is applied through the same atomic confirmation logic.

**B2 — Cancel Unfunded Escrow** [R B2, Fig 3.16, SD B2]

1. **B2-AC1** Given `AWAITING_SELLER` or `AWAITING_FUNDING` with no PENDING/UNKNOWN attempt
   and no confirmed receipt, When the Buyer cancels with a reason, Then the escrow becomes
   `CANCELLED` atomically, funding is disabled, and it is audited.
2. **B2-AC2 (invalid state)** Given `FUNDING_PENDING` (attempt PENDING or UNKNOWN), `HELD` or
   later, Then rejected; money state unchanged.
3. **B2-AC3 (duplicate)** Given already `CANCELLED`, When the Buyer requests cancellation
   again (with any operation reference), Then the existing cancellation result is returned
   (200) and nothing changes [R SD B2 "[Already CANCELLED] CANCELLED"].
4. **B2-AC4 (concurrent)** Given cancellation and funding requested concurrently, Then only
   the first committed one takes effect; the other is rejected as stale.
5. **B2-AC5 (unauthorized)** Given the caller is the Seller or a non-participant, Then
   rejected.

---

### User Story 3 — Deliver and release (Priority: P1)

The Seller records delivery or service completion; the Buyer reviews and explicitly accepts;
EPS reserves the full amount and instructs the Partner Bank mock; RELEASED only on confirmed
Bank settlement.

**Why this priority**: Completes the primary lifecycle; demonstrates that delivery never
releases money automatically.

**Independent Test**: From a HELD escrow, record delivery, verify funds still held; accept;
verify RELEASE_PENDING then RELEASED on mock success; repeat with failure and timeout.

**S2 — Record Delivery/Service Completion** [R S2, Fig 3.20, SD S2]

1. **S2-AC1** Given `HELD`, no blocking conditions, caller is the Seller, and evidence
   supplied when the escrow's **captured** policy requires it, Then the escrow becomes
   `DELIVERED`, the Buyer is notified, funds remain held, and it is audited.
2. **S2-AC2 (missing evidence)** Given the captured policy requires evidence and none is
   supplied, Then rejected.
3. **S2-AC3 (policy snapshot)** Given the current policy changed after the escrow was
   created, Then S2 uses the escrow's captured policy, not the current one.
4. **S2-AC4 (blocked)** Given a PENDING refund proposal, an OPEN dispute or a reserved
   payout, Then rejected.
5. **S2-AC5 (invalid state)** Given any state other than `HELD`, Then rejected.
6. **S2-AC6 (duplicate)** Given a repeated identical completion, Then the stored receipt is
   returned.
7. **S2-AC7 (no auto-release)** Given `DELIVERED`, Then no money instruction is created
   until B4 or A1.
8. **S2-AC8 (attachments)** Given an attachment of a disallowed type, over the size limit,
   or more files than the limit, Then the whole submission is rejected and no delivery is
   recorded.

**B4 — Confirm Acceptance and Request Release** and **P2 — Execute and Confirm Release**
[R B4, P2, Figs 3.18, 3.27, SD B4, SD P2]

1. **B4-AC1** Given `DELIVERED`, captured evidence policy satisfied, no blocking conditions,
   caller is the Buyer, When the Buyer confirms acceptance, Then acceptance is saved, the
   full amount is reserved as `RELEASE_PENDING`, a `RELEASE` attempt is created to the Bank
   mock with the fixed Seller destination, and it is audited — the decision and reservation
   commit before the provider call.
2. **B4-AC2 (invalid state)** Given `HELD` (no delivery) or any other state, Then rejected.
3. **B4-AC3 (blocked)** Given a PENDING refund proposal or OPEN dispute, Then rejected.
4. **B4-AC4 (unauthorized)** Given the caller is the Seller, a Merchant or non-participant,
   Then rejected.
5. **B4-AC5 (duplicate)** Given a repeated identical acceptance, Then the saved release
   decision/result is returned; no second attempt.
6. **B4-AC6 (conflict)** Given B4 and U5/U8-accept submitted concurrently, Then exactly one
   commits; the others are rejected as stale.
7. **P2-AC1 (success)** Given a matched, authenticated Bank SUCCEEDED result for the attempt,
   amount, VND and Seller destination, Then the escrow becomes `RELEASED` exactly once and
   the reservation is consumed; audited.
8. **P2-AC2 (confirmed failure)** Given a matched FAILED result proving no money moved,
   Then the attempt becomes FAILED, the escrow stays `RELEASE_PENDING` with the reservation
   locked, and only an A5 same-direction retry is permitted.
9. **P2-AC3 (timeout)** Given no result or an ambiguous result, Then the attempt becomes
   UNKNOWN, the escrow stays `RELEASE_PENDING`, no new money instruction is sent, and only A5
   query is allowed.
10. **P2-AC4 (late/duplicate)** A later matching SUCCEEDED for an UNKNOWN attempt is applied
    once; duplicates return the stored result; stale non-final results are ignored.
11. **P2-AC5 (mismatch)** Mismatched or unauthenticated results are rejected, quarantined
    and flagged; state unchanged.
12. **P2-AC6 (conflict)** Given `RELEASE_PENDING`, Then new disputes, refund proposals,
    refund acceptance and any refund instruction are rejected.
13. **P2-AC7 (invalid instruction)** Given an invalid authorization, destination or an
    opposite-direction intent, Then no provider call is made.

---

### User Story 4 — Track escrows (Priority: P1)

Participants view their escrows: terms, lifecycle state, payment status (including pending
operations with a query reference), delivery, refund proposal and dispute status.

**Why this priority**: Required to operate and demonstrate every other story.

**Independent Test**: As Buyer, Seller and an unrelated user, list and open escrows; verify
visibility rules and pending display.

**U4 — View/Track Escrows** [R U4, Fig 3.10, SD U4]

1. **U4-AC1** Given an authenticated participant, When they list or open escrows, Then only
   escrows where they are Buyer or Seller are returned, showing terms, state, payment status,
   delivery, refund proposal and dispute status.
2. **U4-AC2 (pending)** Given an unresolved operation, Then it is shown as pending with its
   query reference; PENDING/UNKNOWN is never shown as HELD or as a final payout.
3. **U4-AC3 (unauthorized)** Given another user's escrow reference, Then access is denied
   without disclosing whether it exists.
4. **U4-AC4 (empty)** Given no escrows, Then an empty list is shown.
5. **U4-AC5 (unavailable)** Given retrieval is temporarily unavailable, Then a temporary
   error is reported and no status is invented.
6. **U4-AC6 (read-only)** Viewing never changes an escrow or moves money.

---

### User Story 5 — Mutual full refund (Priority: P2)

Either party proposes a full refund; only the proposer may withdraw; the counterpart accepts
or rejects. Acceptance reserves the refund and instructs the original funding provider.

**Why this priority**: The non-dispute exit path when the deal fails amicably.

**Independent Test**: From HELD/DELIVERED, propose, reject, re-propose, withdraw, re-propose,
accept; verify REFUND_PENDING then REFUNDED via the original provider.

**U7 — Propose/Withdraw Full Refund** [R U7, Fig 3.13, SD U7]

1. **U7-AC1** Given `HELD` or `DELIVERED`, no OPEN dispute, no reserved payout and no PENDING
   proposal, When a participant proposes a full refund with a reason, Then a PENDING proposal
   is saved, the counterpart is notified, and S2/B4 become blocked; no money moves.
2. **U7-AC2 (one pending)** Given a PENDING proposal exists, Then a new proposal is rejected.
3. **U7-AC3 (withdraw)** Given the caller is the proposer and the proposal is still PENDING,
   When they withdraw, Then it becomes WITHDRAWN, history is kept, and previously eligible
   actions are restored without reverting a recorded delivery.
4. **U7-AC4 (wrong party)** Given the counterpart or a non-participant attempts to withdraw,
   Then rejected.
5. **U7-AC5 (stale)** Given the proposal was already approved, rejected or invalidated, Then
   withdrawal is rejected.
6. **U7-AC6 (invalid state)** Given any escrow state other than `HELD`/`DELIVERED`, an OPEN
   dispute or a reserved payout, Then proposing is rejected.
7. **U7-AC7 (duplicate)** Repeated identical requests return the recorded result.
8. **U7-AC8 (partial)** Any amount other than the full escrow amount is rejected.

**U8 — Accept/Reject Refund Proposal** and **P3 — Execute and Confirm Refund**
[R U8, P3, Figs 3.14, 3.28, SD U8, SD P3]

1. **U8-AC1 (accept)** Given a PENDING proposal, still-held funds, no OPEN dispute or reserved
   payout, and the caller is the counterpart, When they accept, Then atomically the proposal
   becomes APPROVED, the escrow becomes `REFUND_PENDING` with the full amount reserved, and a
   `REFUND` attempt is created to the **original funding provider and source**; audited.
2. **U8-AC2 (reject)** When the counterpart rejects, Then the proposal becomes REJECTED, no
   payment is made, and eligible actions are restored without reverting delivery.
3. **U8-AC3 (self-approval)** Given the caller is the proposer, Then accept/reject is
   rejected.
4. **U8-AC4 (stale)** Given the proposal is WITHDRAWN, INVALIDATED or already answered, Then
   rejected; a repeated identical response returns the recorded result.
5. **U8-AC5 (race)** Given acceptance concurrent with dispute opening, withdrawal or B4,
   Then exactly one commits.
6. **P3-AC1 (success)** Given a matched, authenticated SUCCEEDED result from the original
   provider for the attempt, amount, VND and original source, Then the escrow becomes
   `REFUNDED` once, the reservation is consumed; audited.
7. **P3-AC2 (failure / timeout / late / duplicate / mismatch)** Same behavior as P2-AC2 to
   P2-AC5, with `REFUND_PENDING` locked and refunds only to the original source.
8. **P3-AC3 (conflict)** Given `REFUND_PENDING`, Then new disputes, B4 and any release
   instruction are rejected.
9. **P3-AC4 (wrong destination)** A refund instruction to any provider or source other than
   the original is never created.

---

### User Story 6 — Disputes and Admin resolution (Priority: P2)

Either party opens one dispute on a held escrow; both submit evidence while it is OPEN; an
Admin reviews the latest evidence and records one reasoned, final full-release or
full-refund decision.

**Why this priority**: Resolves non-amicable outcomes; the only path to a release without
Buyer acceptance.

**Independent Test**: Open a dispute (verifying a pending refund proposal is invalidated),
submit evidence from both sides, attempt a decision on a stale revision, then decide; verify
P2/P3 invocation.

**U5 — Open Dispute** [R U5, Fig 3.11, SD U5]

1. **U5-AC1** Given `HELD` or `DELIVERED`, no prior dispute and no reserved payout, When a
   participant opens a dispute with a reason (and optional proof), Then in one atomic change
   the dispute is OPEN, any PENDING refund proposal becomes INVALIDATED, and S2, B4 and new
   proposals are blocked; funds stay held; audited.
2. **U5-AC2 (one dispute)** Given a dispute was ever opened on the escrow, Then a new one is
   rejected; a repeated identical opening returns the existing dispute.
3. **U5-AC3 (invalid state)** Given `RELEASE_PENDING`, `REFUND_PENDING`, unfunded or terminal
   states, Then rejected.
4. **U5-AC4 (unauthorized)** Given a non-participant, Admin or Merchant, Then rejected.
5. **U5-AC5 (race)** Given dispute opening concurrent with B4 or U8 acceptance, Then the
   first committed transition wins and the other is rejected.

**U6 — Submit Dispute Evidence** [R U6, Fig 3.12, SD U6]

1. **U6-AC1** Given an OPEN dispute and the caller is Buyer or Seller of that escrow, When
   they submit evidence with a short explanation, Then it is appended once with author and
   time, the evidence revision increments, it is audited, and it becomes visible to both
   parties and Admin.
2. **U6-AC2 (closed)** Given the Admin decision committed first, Then evidence is rejected
   (evidence window closed).
3. **U6-AC3 (invalid / unauthorized)** Invalid evidence or a non-participant caller is
   rejected; no partial receipt.
4. **U6-AC4 (duplicate)** A repeated identical submission reference returns the original
   receipt.
5. **U6-AC5 (immutability)** Submitted evidence cannot be edited or deleted.
6. **U6-AC6 (attachments)** Given a text explanation with valid attachments, Then all files
   are stored with the entry; given any invalid file (type, size, count), Then the whole
   submission is rejected.
7. **U6-AC7 (attachment access)** Given a Merchant client, non-participant or
   unauthenticated caller requests an evidence file, Then access is denied without
   disclosing that it exists.

**A1 — Review and Resolve Dispute** [R A1, Fig 3.21, SD A1]

1. **A1-AC1** Given an OPEN dispute, held funds, no reserved payout, an authenticated Admin
   who has reviewed the **latest** evidence revision, When they choose full release or full
   refund and enter a non-empty reason, Then in one atomic change the dispute becomes
   RESOLVED, evidence closes, the escrow becomes `RELEASE_PENDING` or `REFUND_PENDING`, and
   P2 (Bank, to Seller destination) or P3 (original source) is invoked; audited with reason.
2. **A1-AC2 (stale revision)** Given new evidence was appended after the revision the Admin
   reviewed, Then the decision is rejected and the new evidence is shown for fresh review.
3. **A1-AC3 (missing reason)** Given an empty reason, Then rejected.
4. **A1-AC4 (single decision)** Given the dispute is already RESOLVED, Then a second or
   conflicting decision is rejected; a repeat of the same decision returns it.
5. **A1-AC5 (no split / appeal)** Only full release or full refund is accepted; no appeal
   exists.
6. **A1-AC6 (unauthorized)** Non-Admin callers, and Admins without `DISPUTE_RESOLVE`, are
   rejected (the same permission check applies to A2–A5 per FR-075).
7. **A1-AC7 (locked direction)** Given the provider later fails or is uncertain, Then the
   chosen direction stays locked; only A5 query or same-direction retry applies.
8. **A1-AC8** A1 release does not require Buyer acceptance or delivery.

---

### User Story 7 — Reconciliation of pending and failed payments (Priority: P2)

An Admin queries the original provider for unknown outcomes and, only for provider-confirmed
failed payouts with no money moved, requests one same-direction retry.

**Why this priority**: Without it, timeouts leave escrows stuck; it is the only safe recovery
path.

**Independent Test**: Force an UNKNOWN funding and an UNKNOWN release; query each with the
mock returning SUCCEEDED, FAILED and still-UNKNOWN; force a FAILED release and retry.

**A5 — Reconcile Pending Transactions/Retry Confirmed-Failed Transfers**
[R A5, Fig 3.25, SD A5]

1. **A5-AC1 (query success)** Given an attempt PENDING/UNKNOWN, When the Admin queries the
   original provider and a matched SUCCEEDED result is returned, Then P1/P2/P3 is applied
   once via the same atomic confirmation logic as callbacks.
2. **A5-AC2 (still unknown)** Given the query returns PENDING, UNKNOWN, times out or
   mismatches, Then the attempt stays unresolved, the lock is kept, and no retry is allowed.
3. **A5-AC3 (funding failed)** Given a confirmed funding FAILED with no collection, Then the
   escrow returns to `AWAITING_FUNDING`; Admin cannot retry funding — only the Buyer may
   fund again.
4. **A5-AC4 (payout retry)** Given a payout attempt confirmed FAILED with no money moved
   (including a `NOT_FOUND` answer accepted under FR-032) and
   no active/newer attempt, When the Admin explicitly requests a retry, Then exactly one new
   linked attempt is created with the same amount, direction and beneficiary/source, and P2
   or P3 is invoked; audited.
5. **A5-AC5 (unsafe retry)** Given the attempt is PENDING/UNKNOWN, already SUCCEEDED, or a
   newer active attempt exists, Then retry is rejected (the active attempt is reused).
6. **A5-AC6 (no manual success)** No function exists for any user to mark an attempt
   SUCCEEDED, set `HELD`/`RELEASED`/`REFUNDED`, or switch payout direction.
7. **A5-AC7 (race)** Given a callback and an A5 query result arrive concurrently, Then exactly
   one is applied.
8. **A5-AC8 (unauthorized)** Non-Admin or unknown attempt references are rejected.

---

### User Story 8 — Merchant/Marketplace integration (Priority: P3)

A pre-provisioned Merchant client creates escrows on behalf of its bound Seller and polls only
its own escrows' status.

**Why this priority**: Integration channel; the human flows already deliver the full
lifecycle.

**Independent Test**: With two Merchant clients, create escrows via B1.API, poll own and
other-client references, attempt human login with Merchant credentials.

**B1.API — Create Escrow (Merchant variant)** [R B1, SD B1.API]

1. **B1.API-AC1** Given valid Merchant client credentials and a Seller equal to the client's
   bound Seller, When the client submits valid B1 terms with a client-scoped operation
   reference and a Buyer, Then the escrow is saved as `AWAITING_SELLER` with client
   ownership, and the escrow reference and state are returned.
2. **B1.API-AC2 (unauthenticated)** Invalid or missing credentials → rejected; no data.
3. **B1.API-AC3 (wrong Seller)** Any Seller other than the bound Seller → rejected.
4. **B1.API-AC4 (duplicate / conflict)** Same scoped reference with identical content returns
   the existing escrow; changed content is rejected.
5. **B1.API-AC5 (no authority)** The Merchant cannot assert Seller consent, Buyer funding,
   delivery, release, refund or dispute; the real Seller performs S1 and the Buyer performs
   B3/B4 with human MFA.
6. **B1.API-AC6 (role flags)** Requests attempting to set privileged flags are rejected.

**U4.API — View/Track Escrows (Merchant variant)** [R U4, SD U4.API]

1. **U4.API-AC1** Given valid Merchant credentials and an escrow owned by that client, Then
   the current truthful status is returned; pending results include a query reference.
2. **U4.API-AC2 (cross-client)** Given another client's or an unknown reference, Then
   rejected without disclosing data.
3. **U4.API-AC3 (data minimization)** Responses never include private dispute evidence or
   Admin audit data.
4. **U4.API-AC4 (read-only)** Polling never initiates or authorizes any payment or
   participant action.
5. **U4.API-AC5 (unavailable)** Temporary unavailability is reported without inventing a
   status.

---

### User Story 9 — Policy, analytics and audit (Priority: P3)

Admins configure the evidence-required flag for GOODS and SERVICES for future escrows, view
basic simulated analytics, and read the immutable audit trail.

**Why this priority**: Supporting administration; not required for a single escrow to
complete.

**Independent Test**: Change a flag, create an escrow, verify it captures the new version
while older escrows keep theirs; view analytics and audit with filters.

**A2 — Configure Escrow Policy Parameters** [R A2, Fig 3.22, SD A2]

1. **A2-AC1** Given an authenticated Admin, When they change the evidence-required flag for
   GOODS and/or SERVICES with a change reason and the version they edited is still current,
   Then a new policy version is published for escrows created afterwards; existing
   snapshots are unchanged; before/after values are audited.
2. **A2-AC2 (no change)** Identical settings → no new version.
3. **A2-AC3 (concurrent)** Given another Admin published a newer version first, Then the
   update is rejected and fresh review is required.
4. **A2-AC4 (unsupported)** Attempts to configure anything else (fees, currency, automatic
   release, milestones, splits) are rejected.
5. **A2-AC5 (defaults)** The initial policy is GOODS evidence optional, SERVICES evidence
   required [SD S2].

**A3 — View Basic Analytics** [R A3, Fig 3.23, SD A3]

1. **A3-AC1** Given an Admin and valid period and transaction-type filters, Then counts and
   VND totals per escrow lifecycle state are shown with observation time and a "simulated
   data" label; pending amounts are shown separately from final outcomes.
2. **A3-AC2 (accounting)** Funds in pending or failed-reserved payouts are counted within
   held funds exactly once; unconfirmed funding is excluded from held amounts.
3. **A3-AC3 (empty)** No matching records → zero totals.
4. **A3-AC4 (invalid / unauthorized)** Invalid interval or non-Admin → rejected; no analytics
   disclosed.
5. **A3-AC5 (consistency)** Totals equal the sums derived from recorded escrow states.
6. **A3-AC6** Viewing never changes records.

**A4 — View Audit Trail** [R A4, Fig 3.24, SD A4]

1. **A4-AC1** Given an Admin, When they filter by escrow reference, period or event type,
   Then ordered attributable events with correlation references are shown read-only.
2. **A4-AC2 (secrets)** Passwords, MFA secrets/codes, tokens and client secrets never
   appear; personal data is masked.
3. **A4-AC3 (immutability)** Any attempt to edit or delete audit records is rejected.
4. **A4-AC4 (empty / unavailable / unauthorized)** No matches → empty result; unavailable →
   reported, no fabricated events; non-Admin → rejected.

---

### Edge Cases

- **Provider timeout**: never interpreted as failure; attempt UNKNOWN, escrow stays in its
  `*_PENDING` state; no cancellation, no new funding attempt, no new money instruction; A5
  query only.
- **Late callback after UNKNOWN**: matched success applied once.
- **Late success after confirmed FAILED or after CANCELLED**: quarantined, flagged, never
  credited or applied (see UQ-7).
- **Duplicate callbacks**: acknowledged with stored result; no second effect.
- **Callback vs A5 query race**: one atomic confirmation path; exactly one applies.
- **Conflicting payouts**: release and refund intents are mutually exclusive per escrow; the
  first committed reservation wins.
- **Dispute vs B4 vs U8 accept race**: first committed transition wins.
- **Evidence vs Admin decision race**: if evidence commits first the decision is rejected for
  stale revision; if the decision commits first the evidence is rejected.
- **Policy changed mid-escrow**: escrow uses its captured snapshot.
- **Seller never responds / Buyer never funds or accepts**: no automatic expiry or release
  exists (UQ-5).
- **Logout during pending payment**: the pending operation continues.
- **Interruption/restart**: pending attempts, references and snapshots persist; reconciliation
  resumes without duplicate transfers.

---

## Requirements *(mandatory)*

### Functional Requirements

**Identity and access**

- **FR-001**: System MUST let a Guest register an ordinary account only after successful MFA
  enrollment (U1).
- **FR-002**: System MUST require password + MFA for every human login, including Admin (U2).
  The MFA factor is an authenticator-app time-based one-time code: U1 enrollment shows a QR
  code/secret and activates the account only after a valid code is entered; U2 rejects
  invalid, expired or already-used codes. Pre-provisioned Admins are enrolled by the setup
  step, which outputs their secret once. No recovery codes exist in the MVP; a lost factor
  requires re-provisioning outside the application via the operator command `reset-mfa`,
  which returns the account to `PENDING_MFA_ENROLLMENT` with a new enrollment and is
  audited.
- **FR-003**: System MUST invalidate the server session on logout; repeated logout is
  idempotent (U3).
- **FR-004**: System MUST NOT allow public registration to create or grant Admin or Merchant
  privileges; Admin accounts MUST be pre-provisioned.
- **FR-005**: System MUST authenticate Merchant clients with separate client credentials that
  are rejected by human login, and MUST bind each client to one pre-provisioned Seller.
- **FR-006**: System MUST check role, escrow participation (Buyer/Seller) and Merchant
  ownership on every protected operation, denying access without disclosing data.
- **FR-007**: System MUST generate one simulated payout destination (a simulated bank
  account reference, clearly labelled as simulated) for each ordinary account when it is
  activated (U1). It MUST NOT be editable by users, and B1/B1.API MUST capture the Seller's
  destination onto the escrow at creation; P2 MUST pay only that captured destination.
- **FR-008**: Passwords MUST have at least 8 characters; after 5 consecutive failed login
  attempts the account MUST be locked for 15 minutes (both configurable; AS-21). Lockouts are
  audited.

**Escrow lifecycle**

- **FR-010**: System MUST implement exactly the escrow states and transitions in §3.1–3.2 and
  reject all others.
- **FR-011**: System MUST create escrows with one Buyer, one distinct Seller, type GOODS or
  SERVICES, an integer VND amount > 0, deliverable, acceptance criteria, the current policy
  snapshot and the Seller destination (B1, B1.API). Neither party may be an Admin account
  (ACT-6). The policy snapshot stores the policy version and the copied values of both
  evidence-required flags (AS-16).
- **FR-012**: System MUST require Seller acceptance (S1) before any funding; accepted terms
  MUST be immutable.
- **FR-013**: System MUST allow Buyer cancellation only in `AWAITING_SELLER`/`AWAITING_FUNDING`
  with no PENDING/UNKNOWN attempt and no confirmed receipt (B2).
- **FR-014**: Recording delivery (S2) MUST set `DELIVERED` only and MUST NOT release funds;
  it MUST enforce the escrow's captured evidence policy.
- **FR-015**: Buyer release (B4) MUST require `DELIVERED`, satisfied captured evidence policy
  (re-verified against the stored delivery record, AS-10),
  and no PENDING proposal, OPEN dispute or reserved payout before reserving
  `RELEASE_PENDING` and invoking P2.
- **FR-016**: System MUST notify the counterpart of: escrow creation (Seller), delivery
  (Buyer), refund proposal (counterpart) — see UQ-6 for channel.

**Payments**

- **FR-020**: Funding (B3) MUST create exactly one `FUNDING` attempt to the Buyer-chosen Bank
  or Gateway mock for the full amount; at most one non-final attempt per escrow.
- **FR-021**: Only an authenticated provider result matched on escrow, operation, attempt,
  full amount, VND and destination/source MAY set `HELD` (P1), `RELEASED` (P2) or
  `REFUNDED` (P3).
- **FR-022**: Release MUST be executed only via the Partner Bank mock to the Seller
  destination fixed on the escrow.
- **FR-023**: Refund MUST be executed only via the original funding provider to the original
  funding source. The original source is the source reference returned in the provider's
  P1 success confirmation (Bank: the Buyer's simulated bank account; Gateway: a simulated
  instrument token), stored atomically with `HELD`; P3 results MUST match it (AS-13).
- **FR-024**: Release MAY be initiated only by B4 or an A1 release decision; refund only by
  U8 acceptance or an A1 refund decision. An A5 retry (FR-027) re-executes an existing
  decision in the same direction; it never initiates a new one.
- **FR-025**: The payout decision and exclusive full-amount reservation MUST be committed
  before the provider is called.
- **FR-026**: Timeouts and ambiguous results MUST set the attempt to UNKNOWN and keep the
  escrow in its pending state; they MUST NOT be treated as failure. A `PENDING` attempt with
  no provider result after the configurable result-wait period MUST be set to `UNKNOWN`
  automatically (audited `ATTEMPT_UNKNOWN`).
- **FR-027**: A retry MUST only follow a provider-confirmed FAILED result proving no money
  moved; funding retries are new Buyer B3 attempts; payout retries are Admin A5 linked
  attempts with identical amount, direction and beneficiary/source.
- **FR-028**: Every money-affecting request and provider message MUST be idempotent: identical
  repeats return the stored result; same reference with different content is rejected.
  The client generates one operation reference per user action and resends it on retry;
  references are unique per actor and operation type, and per client for Merchants (AS-12).
- **FR-029**: Once a payout is reserved, the opposite payout, new disputes and new refund
  proposals MUST be rejected.
- **FR-030**: Mismatched, unauthenticated or contradictory provider results MUST be rejected,
  quarantined, audited and flagged for reconciliation without state change.
- **FR-031**: The simulated providers MUST be able to produce SUCCEEDED, FAILED, delayed
  (late callback), duplicate and no-response outcomes so every acceptance criterion can be
  demonstrated; this control belongs to the mock provider side, never to EPS participants
  or Admin functions. A separate mock-provider control panel, outside the EPS interface,
  MUST list attempts awaiting a result and let a tester choose per attempt: succeed, fail
  (no money moved), stay pending, never answer (timeout), answer late, or answer twice.
- **FR-032**: A provider status answer `NOT_FOUND` for an EPS attempt reference MAY be
  treated as a confirmed FAILED result (no money moved) only if (a) the provider, on giving
  that answer, permanently voids the reference so that any later instruction carrying it is
  rejected and never executed, and (b) the attempt was created longer ago than the dispatch
  timeout plus a grace period. Otherwise `NOT_FOUND` leaves the attempt unresolved
  (query-only). This guarantees that a retry can never coexist with a late original
  instruction.

**Refund proposals**

- **FR-040**: Buyer or Seller MAY propose a full refund only from `HELD`/`DELIVERED` with no
  OPEN dispute, no reserved payout and no other PENDING proposal (U7). After a rejection or
  withdrawal either party MAY propose again, with no cooldown or count limit (AS-14).
- **FR-041**: Only the proposer MAY withdraw a PENDING proposal; only the counterpart MAY
  accept or reject it; self-approval MUST be rejected (U7, U8).
- **FR-042**: A PENDING proposal MUST block S2 and B4; withdrawal/rejection MUST restore
  eligible actions without reverting a recorded delivery.
- **FR-043**: Acceptance MUST atomically approve the proposal, reserve `REFUND_PENDING` and
  invoke P3.

**Disputes**

- **FR-050**: Only the Buyer or Seller MAY open a dispute, only from `HELD`/`DELIVERED`, once per
  escrow, with no reserved payout (U5).
- **FR-051**: Opening a dispute MUST atomically invalidate any PENDING refund proposal and
  block S2, B4 and new proposals.
- **FR-052**: Both parties MAY append evidence while the dispute is OPEN; evidence is
  append-only, records author and time, and increments the evidence revision (U6). Proof
  submitted when opening the dispute (U5) is revision 1; each U6 submission adds 1. The
  delivery record is shown to the Admin as context but is not a revision (AS-17).
- **FR-053**: The Admin decision MUST be exactly one of full release or full refund, include a
  non-empty reason, state the evidence revision number the Admin reviewed (rejected if a
  newer revision exists), and be final; no split outcome or
  appeal (A1).
- **FR-054**: After a decision, the chosen payout direction MUST remain locked even if the
  provider fails or is uncertain.

**Merchant**

- **FR-060**: Merchant clients MAY only create escrows for their bound Seller (B1.API) and read
  status of escrows they own (U4.API). Escrows the bound Seller joined outside the API are
  not visible to the Merchant. For Merchant-created escrows the named Buyer may cancel (B2)
  and the Seller may reject (S1) as usual (AS-18).
- **FR-061**: Merchant responses MUST exclude private dispute evidence and Admin audit data.
- **FR-062**: Merchant polling MUST NOT initiate or authorize payment or participant actions.

**Administration**

- **FR-070**: Admin policy configuration MUST be limited to the evidence-required flag per
  GOODS/SERVICES, require a change reason, publish a new version only on change, reject stale
  edits, and apply only to escrows created afterwards (A2).
- **FR-071**: Analytics MUST show counts and VND totals by lifecycle state, filterable by
  period (filtered by escrow creation time) and transaction type, labelled as simulated,
  separating pending from final, and consistent with recorded states (A3).
- **FR-072**: The audit trail MUST be read-only, filterable by escrow reference, period and
  event type, and MUST exclude secrets (A4).
- **FR-073**: Reconciliation (A5) MUST query the original provider by the original reference,
  apply results through the same atomic confirmation logic as callbacks, and allow retries
  only per FR-027. Each retry MUST include a written reason; there is no retry count limit,
  but only one active attempt may exist. Reconciliation flags stay visible until a matched
  provider result closes them; Admins cannot dismiss them (AS-20).
- **FR-074**: No user, including Admin, MAY manually mark a transfer successful, set a
  money-final state, or reverse a payout direction.
- **FR-075**: Each Admin use case MUST check its own permission (ACT-5) in addition to the
  Admin role: A1 `DISPUTE_RESOLVE`, A2 `POLICY_MANAGE`, A3 `ANALYTICS_VIEW`, A4 `AUDIT_VIEW`,
  A5 `RECONCILE`. An Admin without the permission is rejected and the denial is audited.
  Permissions are assigned at provisioning; no in-app permission management exists.

**Data and audit**

- **FR-080**: All amounts MUST be whole VND integers; partial amounts are rejected.
- **FR-081**: The following MUST be audited with actor, timestamp, previous/new state, reason
  (where applicable) and correlation reference: every committed state change (escrow,
  attempt, proposal, dispute, account); login success and failure, lockout, logout and MFA
  enrollment; access denials on escrow and Admin operations; every provider message
  including quarantined ones; every Admin action, including Admin reads (A1 dispute
  list/review, A2 policy view, A3 analytics, A4 audit trail, A5 worklists and flags), which
  record `ADMIN_VIEWED` with permission, filters and correlation id but no result data.
  Read-only views by participants and Merchant clients are not audited. Audit records are
  append-only (AS-19).
- **FR-082**: State changes and their audit records MUST commit atomically; concurrent
  conflicting requests MUST result in exactly one committed outcome.
- **FR-083**: Pending attempts, provider references, policy snapshots and original funding
  source MUST survive interruption so reconciliation can resume without duplicate transfers.
- **FR-084**: Passwords, MFA secrets, tokens and client secrets MUST never be logged or shown.
- **FR-085**: All funds, providers and data MUST be labelled simulated and use synthetic data.

**Evidence (delivery S2 and dispute U5/U6)**

- **FR-086**: Evidence MUST consist of a required text explanation plus zero or more file
  attachments; when the captured policy requires delivery evidence (S2), at least one
  attachment MUST be supplied; when it is optional, zero or more attachments are accepted
  (AS-15).
- **FR-087**: Attachments MUST be validated on the backend against an allowed file-type list,
  a per-file size limit and a per-submission file-count limit (defaults in AS-9) by checking
  actual content, not only the file name; any invalid file rejects the whole submission (no
  partial receipt).
- **FR-088**: Attachments MUST be immutable once accepted and MUST be downloadable only by
  the escrow's Buyer, Seller and Admins holding `DISPUTE_RESOLVE`; Merchant clients and
  other users MUST be denied.
  Every accepted attachment MUST be audited (author, time, file name, size, content
  fingerprint) without its content.

### Key Entities

- **Account**: human identity (login identifier, protected password, MFA enrollment, status,
  role: ordinary or Admin; Admin accounts also hold a set of named permissions, ACT-5). Ordinary accounts act as Buyer or Seller per escrow.
- **Merchant Client**: machine identity with protected credentials, bound to one Seller
  account; owns escrows it created.
- **Session**: authenticated, role-scoped human session; revocable.
- **Escrow**: Buyer, Seller, type, amount (VND), deliverable, acceptance criteria, state,
  policy snapshot reference, Seller destination, original funding provider/source (once
  funded), owning Merchant client (optional), operation reference.
- **Policy Version**: version number, evidence-required flags for GOODS and SERVICES, change
  reason, author, effective time.
- **Payout Destination**: simulated bank account reference generated for an ordinary account
  at activation; immutable; copied onto each escrow where the account is Seller.
- **Delivery Record**: completion details and evidence, author, time.
- **Evidence Attachment**: file belonging to a delivery record or dispute evidence entry;
  name, type, size, content fingerprint, uploader, time; immutable.
- **Payment Attempt**: kind, provider, escrow, amount, currency, beneficiary/source, EPS
  reference, idempotency key, provider reference, state, link to retried attempt.
- **Provider Message**: received callback or query result, authentication outcome, match
  outcome, quarantine flag.
- **Refund Proposal**: escrow, proposer, reason, state, responder, timestamps.
- **Dispute**: escrow, opener, reason, state, evidence revision, decision, decision reason,
  deciding Admin.
- **Dispute Evidence**: dispute, author, explanation, content, time, revision number.
- **Audit Event**: actor, action, escrow/correlation reference, previous/new state, reason,
  timestamp; immutable.
- **Reconciliation Flag**: attempt or provider message needing Admin attention.

---

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A tester can take one escrow from creation to RELEASED (and another to
  REFUNDED) using only the application and simulated providers in under 10 minutes each.
- **SC-002**: 100% of the transitions in §3.2 and 100% of the listed acceptance criteria have
  a passing automated test.
- **SC-003**: Across a test of 100 rounds of concurrent conflicting requests (release vs
  refund vs dispute; duplicate funding; duplicate callbacks), zero escrows end with more than
  one final payout, more than one credit, or a payout in a different direction than decided.
- **SC-004**: 0 escrows reach HELD, RELEASED or REFUNDED without a matched provider
  confirmation; 0 timeouts are recorded as FAILED.
- **SC-005**: 100% of escrow state changes and Admin actions have a corresponding audit event
  with actor, time and reason where required; 0 audit records contain secrets.
- **SC-006**: 0 unauthorized reads succeed in a test matrix covering every protected operation
  × {non-participant, wrong role, other Merchant client, unauthenticated}.
- **SC-007**: 95% of create and query operations complete within 2 seconds with 20 concurrent
  sessions and 1,000 simulated escrows, excluding provider waiting [R §3.5].
- **SC-008**: Analytics totals match totals recomputed from escrow records in 100% of checks.

---

## Assumptions

- **AS-1**: Buyer identifies the Seller, and a Merchant identifies the Buyer, by an existing
  account's login identifier (report says "distinct existing users" without specifying how).
- **AS-2**: Merchant clients and their Seller bindings are pre-provisioned by setup/seed data;
  the report defines no use case for managing them.
- **AS-3**: Multiple Admin accounts may exist (SD A2 "Another Admin changed policy").
- **AS-4**: Dispute evidence is visible to both parties and Admin [Fig 3.12 "share with
  parties/Admin"]; never to Merchants.
- **AS-5**: After a confirmed funding FAILED, the Buyer may choose either provider for the next
  attempt.
- **AS-6**: The provider result-wait period after which a `PENDING` attempt becomes `UNKNOWN`
  is a configurable simulation value (default 120 s) (FR-026).
- **AS-7**: Notifications are in-app status changes visible on next view; no e-mail/SMS.
- **AS-9**: Default attachment limits: allowed types PDF, PNG, JPEG and plain text; at most
  10 MB per file; at most 5 files per submission. These are configurable simulation values;
  the report sets none.
- **AS-10 (F1)**: B4 re-verifies the captured evidence policy against the stored delivery
  record; no new rule.
- **AS-11 (F2)**: Attempt `PENDING` = still processing; `UNKNOWN` = timeout/ambiguous. Both are
  non-final and query-only.
- **AS-12 (F3)**: Operation references are client-generated per user action, unique per actor
  and operation type (per client for Merchants).
- **AS-13 (F4)**: "Original source" = source reference in the provider's P1 success
  confirmation, stored with `HELD` [R Fig 3.26 "retain source"].
- **AS-14 (F5)**: Re-proposal after rejection/withdrawal is allowed; no cooldown or limit.
- **AS-15 (F6)**: S2 always requires a text description; "evidence required" means at least
  one attachment; "optional" means zero or more [R SD S2 defaults: Goods optional, Services
  required].
- **AS-16 (F7)**: The policy snapshot = policy version + copied flag values.
- **AS-17 (F8)**: Dispute-opening proof is revision 1; each U6 submission adds 1; the
  delivery record is context only.
- **AS-18 (F9)**: Merchants see only escrows they created; Buyer B2 and Seller S1 apply to
  Merchant-created escrows.
- **AS-19 (F10, amended by analysis C2)**: Audit scope as listed in FR-081; Admin reads are
  audited as `ADMIN_VIEWED`; participant and Merchant read-only views are not.
- **AS-23 (analysis L4)**: Returning `ACCOUNT_LOCKED` (423) during lockout is an accepted
  minor disclosure (the identifier exists); all other login failures stay generic.
- **AS-22 (analysis C1)**: The simulated providers void a reference when answering
  `NOT_FOUND`; the grace period beyond the dispatch timeout defaults to 30 s.
- **AS-20 (F11)**: A5 retries need a written reason; no count limit; one active attempt;
  flags close only on a matched provider result.
- **AS-21 (F12)**: Password min 8 characters; lockout 15 minutes after 5 consecutive failures.
- **AS-8**: (Confirmed 2026-11-23) MFA uses authenticator-app time-based one-time codes; the
  report requires an "enrolled MFA factor" without naming one. No recovery codes.

---

## Undetermined Requirements

The report does not determine the following. No rule has been invented; each needs
confirmation (via `/speckit-clarify`) or is handled by the stated assumption.

| ID | Topic | What the report says | Gap | MVP handling |
|---|---|---|---|---|
| UQ-1 | Seller payout destination | B1 "capture … Seller destination"; P2 pays "fixed Seller destination" | No use case defines how a Seller supplies or changes a destination | **Resolved 2026-11-23**: auto-generated simulated bank account per ordinary account at activation; not user-editable (FR-007) |
| UQ-2 | Evidence format | S2 "delivery information … required evidence"; U6 "evidence and a short explanation" | Whether evidence is text only or includes file uploads (and size/type limits) | **Resolved 2026-11-23**: text plus file attachments with type and size limits (FR-086–FR-088); specific limits are AS-9 defaults |
| UQ-3 | Password and lockout rules | None | Strength rules, lockout after failures | **Resolved 2026-11-23**: FR-008 (min 8 chars; 5 failures → 15-min lock) |
| UQ-4 | Session lifetime | Sessions can expire (U3) | Duration not specified | Configurable value; not a business rule |
| UQ-5 | Time limits | No expiry for Seller response, funding, delivery or acceptance; automatic release forbidden | Whether stale escrows expire | No automatic expiry; parties use B2, U7/U8 or U5 |
| UQ-6 | Notification channel | "notify the Seller/Buyer/counterpart" | Channel unspecified | AS-7 (in-app) |
| UQ-7 | Money received for a cancelled/failed escrow | P1: contradiction is flagged, never credited or reopened | How such simulated money is returned | Quarantine + reconciliation flag only; return flow out of MVP scope |
| UQ-8 | Admin as escrow participant | Admin is pre-provisioned; Buyer/Seller are ordinary-account roles | Whether an Admin account may also be Buyer/Seller | **Resolved 2026-11-23**: Admin accounts may not be Buyer or Seller (ACT-6) |
| UQ-9 | Escrow amount maximum | Integer VND > 0 | Upper bound | No business maximum; technical bound only |
| UQ-10 | Who views another escrow's Merchant data | Merchant sees own escrow status | Exact fields in U4.API response | Lifecycle state, amount, type, timestamps, pending query reference; no evidence, no audit, no personal data beyond references |
