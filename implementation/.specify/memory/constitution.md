<!--
Sync Impact Report
==================
Version change: (unversioned template) → 1.0.0
Bump rationale: Initial ratification; every placeholder replaced with project-specific governance.

Principles (template slot → new title):
  [PRINCIPLE_1_NAME] → I. Academic MVP Scope Boundary
  [PRINCIPLE_2_NAME] → II. Backend-Authoritative Escrow Lifecycle
  [PRINCIPLE_3_NAME] → III. Provider-Confirmed, Idempotent Money Movement
  [PRINCIPLE_4_NAME] → IV. Dispute Precedence & Accountable Administration
  [PRINCIPLE_5_NAME] → V. Security & Least-Privilege Access
  (added)            → VI. Data Integrity & Immutable Audit
  (added)            → VII. Modular Domain Architecture
  (added)            → VIII. Incremental, Test-Backed, Requirement-Faithful Delivery

Added sections:
  - Technology Stack & Platform Constraints   (was [SECTION_2_NAME])
  - Documentation & Quality Gates             (was [SECTION_3_NAME])
  - Governance (filled)

Removed sections: none

Source of truth analysed: docs/EPS_Report.pdf (Ch. 3: use cases U1–U8, B1–B4, S1–S2,
A1–A5, P1–P3; activity/sequence diagrams; §3.5 non-functional requirements).

Dependent templates: not modified by this command (they read the constitution at runtime).
  ⚠ .specify/templates/plan-template.md "Constitution Check" gate should be filled per feature
    from Principles I–VIII during /speckit-plan.

Deferred TODOs: none.
-->

# Escrow Payment System (EPS) MVP Constitution

The authoritative business requirements are in `docs/EPS_Report.pdf`. Where this constitution
and the report agree, both bind. Where a specification would contradict either, the
specification is wrong until this constitution is amended.

## Core Principles

### I. Academic MVP Scope Boundary

- EPS is an **academic escrow simulation** for GOODS and SERVICES. It MUST NOT integrate
  real-money transfers, real bank accounts, real card data, or real payment providers.
- Each escrow has exactly **one Buyer, one distinct Seller, and one full VND amount**.
  Self-trading (Buyer = Seller) MUST be rejected.
- The only lifecycle is: Create → Seller Acceptance → Fund → Hold → Delivery →
  Release **or** Refund (plus Cancel before funding).
- Money providers are limited to a simulated **Partner Bank Mock** and a simulated
  **Payment Gateway Mock**. All funds, providers, and data MUST be labelled as simulated and
  use synthetic data.
- Out of scope and MUST NOT be built: partial payments, partial refunds, milestone payments,
  automatic or time-based release, multi-currency/FX, KYC/AML, real regulatory custody,
  and any feature not traceable to a use case in the report.

Rationale: the report (§3.1) fixes the MVP boundary; scope creep in a financial system adds
risk without academic value.

### II. Backend-Authoritative Escrow Lifecycle

- The backend is the **sole authority** for escrow state. Every transition MUST be validated
  by a backend service against the current persisted state, the actor's role, and the
  actor's relationship to the escrow. Frontends only display state and submit intents.
- Canonical escrow states: `AWAITING_SELLER`, `AWAITING_FUNDING`, `FUNDING_PENDING`, `HELD`,
  `DELIVERED`, `RELEASE_PENDING`, `RELEASED`, `REFUND_PENDING`, `REFUNDED`, `CANCELLED`.
  New states require a constitution amendment.
- The Seller MUST accept the escrow terms (S1) before any funding attempt; accepted terms
  are locked and MUST NOT be edited.
- Cancellation (B2) is allowed only in `AWAITING_SELLER` or `AWAITING_FUNDING` with no
  received or unresolved funding.
- Recording delivery/service completion (S2) MUST set `DELIVERED` only and MUST NEVER
  release funds.
- Buyer release (B4) MUST verify **all** release conditions — state is `DELIVERED`, the
  captured evidence policy is satisfied, and no refund proposal, open dispute, or payout is
  pending — before reserving `RELEASE_PENDING` and invoking P2.
- Any transition attempted from an ineligible or stale state MUST be rejected; a repeated
  identical request MUST return the previously recorded result.

### III. Provider-Confirmed, Idempotent Money Movement

- Only an authenticated, matched provider confirmation of success may establish `HELD`
  (P1), `RELEASED` (P2), or `REFUNDED` (P3). A redirect, button click, timeout, or admin
  action MUST NOT.
- Provider results MUST be matched on escrow, operation, attempt reference, full amount,
  currency (VND), and destination/source; mismatches MUST be rejected and flagged for
  reconciliation.
- An **uncertain/unknown** provider result MUST leave the operation pending
  (`FUNDING_PENDING`, `RELEASE_PENDING`, `REFUND_PENDING`) and permit status queries only.
- A retry is permitted **only after a confirmed failure proving no money moved**. A payout
  retry MUST be a new linked attempt with the same amount, direction, and beneficiary.
  Funding retries after confirmed failure return to `AWAITING_FUNDING` and only the Buyer
  may fund again.
- **Release MUST use the Bank Mock.** **Refund MUST return to the original funding
  provider/source.**
- Every payment operation (funding, release, refund, callbacks, queries, retries) MUST be
  idempotent via stored idempotency/attempt keys: duplicates return the stored result and
  never create a second credit or payout.
- At most one final payout per escrow. Once a release or refund is reserved, the opposite
  payout and any new dispute MUST be blocked.
- Payment execution MUST live in a payment module separate from escrow lifecycle logic and
  communicate with providers only through defined adapter interfaces.

### IV. Dispute Precedence & Accountable Administration

- A dispute (U5) may be opened only from `HELD` or `DELIVERED`, once per escrow, with no
  payout reserved. Opening it MUST, in one atomic state change, invalidate any pending
  refund proposal and block delivery recording and ordinary Buyer release.
- Refund proposals (U7/U8) are full-amount only; only the proposer may withdraw; the
  counterparty (never the proposer) may accept or reject. Acceptance reserves
  `REFUND_PENDING` and invokes P3.
- Admin dispute resolution (A1) MUST select exactly one of full release or full refund,
  MUST record a non-empty reason, and MUST be final; a conflicting second decision MUST be
  rejected.
- Admin reconciliation (A5) may query status and request retries of confirmed-failed
  operations only. Admin MUST NEVER manually mark an external transfer as successful or
  trigger an opposite-direction payout.
- Policy changes (A2) MUST create a new policy version that applies only to escrows created
  afterwards; existing escrow policy snapshots MUST NOT change.

### V. Security & Least-Privilege Access

- Public registration creates **ordinary accounts only**; it MUST NOT grant Admin or
  Merchant privileges. Admin accounts MUST be pre-provisioned.
- Human login (Buyer/Seller/Admin) MUST require password + MFA; accounts activate only after
  successful MFA enrollment; logout MUST invalidate the server session.
- Merchant/Marketplace clients MUST authenticate with separate client credentials that
  cannot be used for human login; a Merchant may create and query only its own escrows,
  bound to its own Seller, and has no refund or dispute authority.
- Every protected operation MUST enforce role checks **and** resource-level checks
  (participant, ownership). Unauthorized access MUST be denied without disclosing data.
- Merchant responses MUST NEVER include private dispute evidence or Admin audit data.
- Passwords MUST be stored with a modern adaptive hash; MFA secrets, client secrets, and
  provider credentials MUST be protected and MUST NOT appear in logs, audit views, or API
  responses. Secrets come from environment configuration, never source control.
- All input MUST be validated on the backend regardless of frontend validation.
- Provider callbacks MUST be authenticated before they are processed.

### VI. Data Integrity & Immutable Audit

- VND amounts MUST be stored and transmitted as **integers** (whole VND); floating-point
  money types are forbidden.
- Each payment attempt MUST persist its EPS attempt reference, idempotency key, provider,
  provider reference, direction, amount, beneficiary/source, and outcome
  (`PENDING`/`UNKNOWN`/`SUCCEEDED`/`FAILED`).
- Each escrow MUST persist the policy snapshot captured at creation and the original funding
  source used for refunds.
- Every state transition and admin action MUST append an audit record with actor, timestamp,
  previous state, new state, reason, and correlation reference. Audit records are
  append-only and MUST NOT be updated or deleted by the application.
- Critical state changes and their audit records MUST commit in one database transaction,
  with row-level locking or optimistic concurrency to serialize concurrent decisions.
- Database constraints (NOT NULL, CHECK, UNIQUE, FK) MUST enforce invariants such as
  positive amounts, Buyer ≠ Seller, one open dispute per escrow, and one final payout per
  escrow.
- Pending operations, references, and snapshots MUST survive restarts so reconciliation can
  resume without duplicate transfers.

### VII. Modular Domain Architecture

- The backend MUST be organized by business domain (e.g. auth/identity, escrow, payments,
  disputes/refunds, policy, admin/audit, providers). Within each domain, API routes,
  services, ORM models, request/response schemas, and provider adapters MUST be separate
  layers.
- Routes handle HTTP concerns only; business rules live in services; models hold no
  orchestration logic.
- Bank Mock and Payment Gateway Mock MUST sit behind explicit adapter interfaces so they are
  swappable and independently testable.
- Business rules MUST NOT be implemented in frontend components.
- Prefer clear, direct code over speculative abstraction; add an abstraction only when a
  second concrete use exists or a principle requires it (e.g. provider adapters).

### VIII. Incremental, Test-Backed, Requirement-Faithful Delivery

- Features are delivered incrementally, each traceable to report use case codes
  (U1–U8, B1–B4, S1–S2, A1–A5, P1–P3).
- Every critical business rule in Principles II–VI MUST have automated tests covering the
  happy path, rejection paths, duplicate/idempotent requests, and uncertain provider
  results. Concurrency-sensitive rules (single payout, dispute vs. release) MUST have tests
  that exercise conflicting requests.
- Business requirements MUST NEVER be silently changed. Any deviation from the report MUST
  be raised explicitly and recorded in the spec or via amendment.
- API contracts MUST be documented (OpenAPI) and kept in sync with the implementation.

## Technology Stack & Platform Constraints

| Concern | Mandated choice |
|---|---|
| Frontend | React + TypeScript + Vite, React Router |
| Backend | Python + FastAPI |
| Database | PostgreSQL |
| ORM / Migrations | SQLAlchemy / Alembic (all schema changes via migrations) |
| API | REST + JSON, documented with OpenAPI / Swagger |
| Backend tests | Pytest |
| Frontend tests | Vitest + React Testing Library |
| Packaging / runtime | Docker + Docker Compose |

- Additional major frameworks, databases, message brokers, or auth platforms MUST NOT be
  introduced without written justification in the plan and explicit approval.
- Mock providers run as part of the local stack; no external network payment calls.
- Performance target (report §3.5, informative): p95 ≤ 2 s for internal create/query
  operations at 20 concurrent sessions and 1,000 simulated escrows.

## Documentation & Quality Gates

The repository MUST maintain, and update in the same change that alters them:

- Architecture documentation (domains, layers, provider adapters).
- Database schema documentation (tables, constraints, migrations).
- API documentation (generated OpenAPI plus usage notes for human and Merchant clients).
- Business state transition documentation (escrow, payment attempt, dispute, and refund
  proposal state machines with guards).
- Setup and deployment instructions (Docker Compose, environment variables, seeded Admin).
- Test documentation (how to run suites; mapping of business rules to tests).

Quality gates for every change:

1. Plans MUST pass a Constitution Check against Principles I–VIII before design work.
2. Backend and frontend test suites MUST pass; new critical rules MUST ship with tests.
3. Migrations MUST apply cleanly to an empty database.
4. Affected documentation MUST be updated in the same change.

## Governance

- This constitution supersedes conflicting practices, specs, plans, and tasks. Every
  specification, implementation plan, task list, and code change MUST comply with it.
- Amendments require: a written proposal stating the change and rationale, review against
  `docs/EPS_Report.pdf`, an updated Sync Impact Report, and a version bump.
- Versioning (semantic): MAJOR for removing or redefining a principle or business rule;
  MINOR for adding a principle/section or materially expanding guidance; PATCH for
  clarifications and wording.
- Reviews MUST verify compliance; any justified exception MUST be documented in the plan's
  Complexity Tracking with the principle it deviates from and why.

**Version**: 1.0.0 | **Ratified**: 2026-11-23 | **Last Amended**: 2026-11-23
