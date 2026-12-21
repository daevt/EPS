# 4.2.2 View (Boundary) Package – Class Specification (EPS)

## Package overview

The View (Boundary) package encapsulates all external interfaces of the Escrow Payment System (EPS) within its Boundary–Control–Entity (BCE) architecture. It isolates presentation rendering, HTTP/REST serialization, and external payment provider protocols from the business logic in the Control package (Section 4.2.3) and the persistent state in the Model package (Section 4.2.1).

Aligned with the sequence diagrams in Section 3.4 and architectural decomposition in Section 4.1.2.2, the package contains six boundary classes: four human-facing UI classes (`AccountUI`, `LoginUI`, `EscrowUI`, `AdminUI`) and two machine-to-machine integration boundaries (`MerchantBoundary`, `PaymentBoundary`).

Conventions shared by every class in this package:

- **Names and types.** Class, enumeration, and value-object names follow Sections 4.2.1 and 4.2.3 without prefixes (no `C_` prefix); attribute and method names use camelCase. Identifiers are `UUID`, human-readable references are `String`, whole VND amounts are `Long`, and timestamps/durations use `DateTime` and `Duration`.
- **Never touches Model entities directly.** Boundary classes never read or write Entity classes of Section 4.2.1 and never compute state transitions. They validate syntactic input formats, obtain `AuthContext` through `AccessControl` or `ClientAccess`, delegate business operations to Control classes, and map results or exceptions into views or HTTP responses.
- **Authorization and session handling.** Human UI boundaries hold the active `sessionToken` locally after `LoginUI` completes MFA. On every protected user action (U4–U8, B1–B4, S1, S2, A1–A5), the boundary first invokes `AccessControl.authorizeRequest(sessionToken, requiredRole)` to obtain a verified `AuthContext` before passing `ctx` to the target domain Control method. On logout (U3), local session state is cleared immediately even if server revocation returns `UNRESOLVED`.
- **Idempotency propagation.** Every state-changing user or API command forwards a client-scoped `operationRef` so repeated requests or retries return the recorded outcome without duplicating side effects.
- **Rejections and secret isolation.** Exceptions raised by Control (`AccessDenied`, `ValidationError`, `StateConflict`, `VersionConflict`) are caught at the boundary and mapped into non-disclosing UI messages or HTTP status codes (`403`, `400`, `409`/`422`). Passwords, OTP codes, MFA secrets, and client secrets are never stored in view state or logged.

### Shared boundary data types (View Models & Payloads)

The boundary layer exchanges the non-persisted value objects defined in Section 4.2.3 (`AuthContext`, `MfaEnrollment`, `MfaChallenge`, `RevocationResult`, `EscrowRequest`, `EscrowFilter`, `EscrowSummary`, `EscrowSnapshot`, `EvidenceFile`, `DisputeReviewSet`, `ProviderResult`, `ConfirmationOutcome`, `AnalyticsFilter`, and `AuditFilter`) together with the following input/presentation DTOs:

| Type | Main fields | Used by |
| --- | --- | --- |
| RegistrationForm | identifier, password, displayName, requestedRole | AccountUI |
| LoginForm | identifier, password | LoginUI |
| MfaSubmitForm | challengeId / enrollmentRef, otpCode | AccountUI, LoginUI |
| EscrowCreatePayload | buyerIdentifier, sellerIdentifier, transactionType (GOODS, SERVICES), amountVnd, deliverable, acceptanceCriteria, clientReference | EscrowUI, MerchantBoundary |
| EvidenceUploadPayload | targetId (escrowId / disputeId), noteOrStatement, files: List\<EvidenceFile> | EscrowUI |
| DisputeResolvePayload | disputeId, decision (RELEASE, REFUND), reviewedRevision, rationale | AdminUI |
| PolicyUpdatePayload | goodsEvidenceRequired, servicesEvidenceRequired, reviewedVersion, reason | AdminUI |
| PaymentCallbackPayload | provider (BANK, GATEWAY), providerMessageId, attemptReference, operation (FUND, RELEASE, REFUND), amountVnd, destination, status, signature | PaymentBoundary |
| HTMLView / RedirectView / JSONResponse | Rendered UI view, redirect target, or serialized JSON payload with HTTP status code | All View classes |

Figure Y (EPS_View_Package_Class_Diagram) shows the six boundary classes, their dependencies on the Control package (Section 4.2.3), and their interactions with human actors, Merchant clients, and Partner Bank / Payment Gateway mocks.

---

## 4.2.2.1 Class AccountUI

**Description:** `AccountUI` manages public ordinary-account registration with MFA enrollment (U1) and authenticated session logout (U3). It calls `AccountControl` for registration and `AccessControl` for session revocation.

**Attributes:**

| Attribute | Datatype | Accessibility | Description |
| --- | --- | --- | --- |
| accountControl | AccountControl | private | Controller handling ordinary account creation and MFA enrollment verification |
| accessControl | AccessControl | private | Controller handling session revocation on logout (U3) |
| currentEnrollmentRef | String | private | Temporary reference of the active MFA enrollment before OTP verification; null when none |
| currentSessionToken | String | private | Reference to the local session token cleared upon logout |

**Methods:**

| Method | Input | Output | Accessibility | Description |
| --- | --- | --- | --- | --- |
| renderRegisterPage | None | HTMLView | public | Displays the public registration form for creating an ordinary user account (U1). |
| handleRegisterSubmit | form: RegistrationForm | HTMLView | public | Calls `AccountControl.createOrdinaryAccount`. Stores `enrollmentRef` and renders MFA enrollment instructions (`otpauthUri`). Maps `ValidationError` to field errors. |
| handleCompleteMfa | form: MfaSubmitForm | RedirectView | public | Calls `AccountControl.completeMfaEnrollment(currentEnrollmentRef, otpCode)`. Clears `currentEnrollmentRef` on success and redirects to `LoginUI`; prompts retry/restart on `ValidationError`. |
| handleLogout | sessionToken: String | RedirectView | public | U3. Calls `AccessControl.revokeSession(sessionToken)`, clears local session state immediately for `REVOKED`, `ALREADY_INVALID`, or `UNRESOLVED` (queuing retry if `UNRESOLVED`), and redirects to `LoginUI`. |

---

## 4.2.2.2 Class LoginUI

**Description:** `LoginUI` manages two-step human login with MFA (U2) for Buyers, Sellers, and pre-provisioned Admins. It delegates credential and MFA verification to `AccessControl` and routes authenticated users to their role-permitted workspace.

**Attributes:**

| Attribute | Datatype | Accessibility | Description |
| --- | --- | --- | --- |
| accessControl | AccessControl | private | Controller handling credential checks and MFA challenge verification |
| activeChallengeId | String | private | Short-lived MFA challenge identifier issued after valid password verification; null when none |
| challengeExpiresAt | DateTime | private | Expiry timestamp of the current MFA challenge; null when none |

**Methods:**

| Method | Input | Output | Accessibility | Description |
| --- | --- | --- | --- | --- |
| renderLoginPage | None | HTMLView | public | Displays the initial login form (identifier and password). |
| handlePrimaryLogin | form: LoginForm | HTMLView | public | Calls `AccessControl.verifyCredentials`. On success, stores `activeChallengeId` and `challengeExpiresAt` and renders the OTP challenge view; on failure, shows a generic login error. |
| handleMfaChallenge | form: MfaSubmitForm | RedirectView | public | Calls `AccessControl.verifyMfaChallenge(activeChallengeId, otpCode)`. Stores the returned `Session` token locally, clears `activeChallengeId`, and redirects to `EscrowUI` (`ORDINARY`) or `AdminUI` (`ADMIN`). |

---

## 4.2.2.3 Class EscrowUI

**Description:** `EscrowUI` provides the Web workspace for Buyer and Seller participants across the escrow lifecycle (B1–B4, S1, S2, U4–U8). Every protected handler first calls `AccessControl.authorizeRequest(sessionToken, ORDINARY)` to obtain `AuthContext`, then delegates to `EscrowControl` or `DisputeControl` and renders UI controls strictly according to `EscrowSnapshot.allowedActions`.

**Attributes:**

| Attribute | Datatype | Accessibility | Description |
| --- | --- | --- | --- |
| accessControl | AccessControl | private | Resolves `sessionToken` into `AuthContext` via `authorizeRequest(sessionToken, ORDINARY)` on every protected request |
| escrowControl | EscrowControl | private | Primary controller driving escrow lifecycle commands and read queries |
| disputeControl | DisputeControl | private | Controller handling supplementary dispute evidence intake (U6) |
| sessionToken | String | private | Active MFA-authenticated session token of the current user |
| activeEscrowId | UUID | private | Identifier of the escrow currently open in detail view; null when none |

**Methods:**

| Method | Input | Output | Accessibility | Description |
| --- | --- | --- | --- | --- |
| renderEscrowList | sessionToken: String, filter: EscrowFilter | HTMLView | public | U4. Calls `AccessControl.authorizeRequest` then `EscrowControl.listEscrows(ctx, filter)` and renders the paginated `EscrowSummary` list (or an explicit empty result). |
| renderEscrowDetail | sessionToken: String, escrowId: UUID | HTMLView | public | U4. Calls `AccessControl.authorizeRequest` then `EscrowControl.getEscrowDetails(ctx, escrowId)` and renders `EscrowSnapshot` (terms, captured policy flags, status, delivery, proposal, dispute, latest attempt) with controls matching `allowedActions`. |
| handleCreateEscrow | sessionToken: String, payload: EscrowCreatePayload, operationRef: String | RedirectView | public | B1. Authorizes session, maps payload to `EscrowRequest`, calls `EscrowControl.createEscrow(ctx, request, operationRef)`, and redirects to the created escrow view (`AWAITING_SELLER`). |
| handleRespondTerms | sessionToken: String, escrowId: UUID, decision: TermsDecision, reason: String | RedirectView | public | S1. Authorizes session, calls `EscrowControl.acceptOrRejectTerms(ctx, escrowId, decision, reason)`, and refreshes the escrow view. |
| handleCancelEscrow | sessionToken: String, escrowId: UUID, operationRef: String | RedirectView | public | B2. Authorizes session, calls `EscrowControl.cancelUnfundedEscrow(ctx, escrowId, operationRef)`, and updates the view to `CANCELLED`. |
| handleInitiateFunding | sessionToken: String, escrowId: UUID, method: FundingMethod, operationRef: String | RedirectView | public | B3. Authorizes session, calls `EscrowControl.initiateFunding(ctx, escrowId, method, operationRef)`, and shows `PaymentAttempt` in `FUNDING_PENDING`; never displays `HELD` until confirmed. |
| handleRecordDelivery | sessionToken: String, payload: EvidenceUploadPayload, operationRef: String | RedirectView | public | S2. Authorizes session, extracts `noteOrStatement` and `files: List<EvidenceFile>` from payload, calls `EscrowControl.recordDelivery(ctx, payload.targetId, payload.noteOrStatement, payload.files, operationRef)`, and updates the view to `DELIVERED`. |
| handleConfirmRelease | sessionToken: String, escrowId: UUID, operationRef: String | RedirectView | public | B4. Authorizes session, calls `EscrowControl.confirmAcceptance(ctx, escrowId, operationRef)`, and renders the release `PaymentAttempt` as `RELEASE_PENDING`. |
| handleProposeRefund | sessionToken: String, escrowId: UUID, reason: String, operationRef: String | RedirectView | public | U7 (propose). Authorizes session, calls `EscrowControl.proposeRefund(ctx, escrowId, reason, operationRef)`, and displays the `PENDING` full-refund proposal. |
| handleWithdrawRefund | sessionToken: String, proposalId: UUID, operationRef: String | RedirectView | public | U7 (withdraw). Authorizes session, calls `EscrowControl.withdrawRefund(ctx, proposalId, operationRef)`, and refreshes allowed actions. |
| handleRespondRefund | sessionToken: String, proposalId: UUID, accept: Boolean, operationRef: String | RedirectView | public | U8. Authorizes session, calls `EscrowControl.respondRefundProposal(ctx, proposalId, accept, operationRef)`, and updates the view to `REFUND_PENDING` (if accepted) or restores eligible actions (if rejected). |
| handleOpenDispute | sessionToken: String, payload: EvidenceUploadPayload, operationRef: String | RedirectView | public | U5. Authorizes session, extracts `noteOrStatement` (reason) and `files: List<EvidenceFile>` from payload, calls `EscrowControl.openDispute(ctx, payload.targetId, payload.noteOrStatement, payload.files, operationRef)`, and refreshes the view to show the `OPEN` dispute. |
| handleSubmitEvidence | sessionToken: String, payload: EvidenceUploadPayload, operationRef: String | RedirectView | public | U6. Authorizes session, extracts `noteOrStatement` and `files: List<EvidenceFile>` from payload, calls `DisputeControl.intakeEvidence(ctx, payload.targetId, payload.noteOrStatement, payload.files, operationRef)`, and appends the new evidence revision. |
| displayError | error: Exception | HTMLView | private | Maps `AccessDenied`, `ValidationError`, or `StateConflict` into non-disclosing UI alerts and reloads snapshot on conflict. |

---

## 4.2.2.4 Class AdminUI

**Description:** `AdminUI` provides the administrative console for `ADMIN` accounts across use cases A1–A5. Every protected handler first calls `AccessControl.authorizeRequest(sessionToken, ADMIN)` to obtain `AuthContext`, then coordinates with `DisputeControl`, `PolicyControl`, `AnalyticsControl`, `AuditControl`, and `PaymentControl`.

**Attributes:**

| Attribute | Datatype | Accessibility | Description |
| --- | --- | --- | --- |
| accessControl | AccessControl | private | Resolves Admin `sessionToken` into `AuthContext` via `authorizeRequest(sessionToken, ADMIN)` |
| disputeControl | DisputeControl | private | Controller for listing and resolving open disputes (A1) |
| policyControl | PolicyControl | private | Controller for viewing and publishing versioned evidence policies (A2) |
| analyticsControl | AnalyticsControl | private | Controller for aggregating simulated escrow metrics into `AnalyticsView` (A3) |
| auditControl | AuditControl | private | Controller for reading masked audit events (A4) |
| paymentControl | PaymentControl | private | Controller for reconciling attempts and retrying failed payouts (A5) |
| currentDisputeReview | DisputeReviewSet | private | Cached review snapshot holding `reviewedRevision` for optimistic check in A1; null when none |
| currentPolicyVersion | Integer | private | Active policy version number loaded before editing to detect `VersionConflict` in A2; null when none |

**Methods:**

| Method | Input | Output | Accessibility | Description |
| --- | --- | --- | --- | --- |
| renderDisputeDashboard | sessionToken: String | HTMLView | public | A1. Authorizes Admin session, then calls `DisputeControl.listOpenDisputes(ctx)` to render open disputes in opening order. |
| renderDisputeReview | sessionToken: String, disputeId: UUID | HTMLView | public | A1. Authorizes Admin session, calls `DisputeControl.reviewLatestEvidence(ctx, disputeId)`, caches `reviewedRevision`, and renders immutable terms, full VND amount, and evidence up to latest revision. |
| handleResolveDispute | sessionToken: String, payload: DisputeResolvePayload, operationRef: String | RedirectView | public | A1. Authorizes Admin session, calls `DisputeControl.resolveDispute(ctx, payload.disputeId, payload.decision, payload.reviewedRevision, payload.rationale, operationRef)`. On `StateConflict` (newer evidence arrived), prompts Admin to reload `renderDisputeReview`. |
| renderPolicyPage | sessionToken: String | HTMLView | public | A2. Authorizes Admin session, calls `PolicyControl.getActivePolicyVersion()`, caches `currentPolicyVersion`, and displays `GOODS`/`SERVICES` evidence flags. |
| handlePublishPolicy | sessionToken: String, payload: PolicyUpdatePayload | RedirectView | public | A2. Authorizes Admin session, calls `PolicyControl.publishNewPolicyVersion(ctx, payload.goodsEvidenceRequired, payload.servicesEvidenceRequired, payload.reviewedVersion, payload.reason)`. Maps `VersionConflict` to a reload prompt. |
| renderAnalyticsDashboard | sessionToken: String, filter: AnalyticsFilter | HTMLView | public | A3. Authorizes Admin session, calls `AnalyticsControl.aggregateRecordedStates(ctx, filter)` and renders `AnalyticsView` (`StateTotal` per group, `unresolvedAttemptCount`, `refreshedAt`, `simulatedLabel`). |
| renderAuditTrail | sessionToken: String, filter: AuditFilter | HTMLView | public | A4. Authorizes Admin session, calls `AuditControl.queryMaskedReadOnlyEvents(ctx, filter)` and renders chronological, read-only, masked `AuditTrail` records. |
| renderReconciliationDashboard | sessionToken: String, statuses: List\<AttemptStatus> | HTMLView | public | A5. Authorizes Admin session, calls `PaymentControl.listAttemptsForReconciliation(ctx, statuses)` to display `PENDING`, `UNKNOWN`, and `FAILED` attempts with discrepancy flags. |
| handleReconcileAttempt | sessionToken: String, attemptId: UUID | RedirectView | public | A5 (query). Authorizes Admin session, calls `PaymentControl.reconcileAttempt(ctx, attemptId)` to query the provider without a new transfer and displays `ConfirmationOutcome`. |
| handleRetryTransfer | sessionToken: String, attemptId: UUID, operationRef: String | RedirectView | public | A5 (retry). Authorizes Admin session, calls `PaymentControl.retryFailedTransfer(ctx, attemptId, operationRef)` for confirmed-failed release/refund attempts and displays the linked `PaymentAttempt`. |

---

## 4.2.2.5 Class MerchantBoundary

**Description:** `MerchantBoundary` exposes API endpoints for external Merchant / Marketplace clients (B1.API and U4.API). It authenticates machine credentials via `ClientAccess`, enforces Seller binding and client ownership scope, and delegates to `EscrowControl`.

**Attributes:**

| Attribute | Datatype | Accessibility | Description |
| --- | --- | --- | --- |
| clientAccess | ClientAccess | private | Authenticates Merchant API credentials and enforces Seller binding/escrow scope |
| escrowControl | EscrowControl | private | Controller executing scoped escrow creation and read queries |

**Methods:**

| Method | Input | Output | Accessibility | Description |
| --- | --- | --- | --- | --- |
| postCreateEscrow | clientId: String, clientSecret: String, payload: EscrowCreatePayload, operationRef: String | JSONResponse | public | B1.API. Calls `ClientAccess.authenticateMerchantClient` and `ClientAccess.enforceSellerBindingAndScope`, invokes `EscrowControl.createEscrow(ctx, request, operationRef)`, and returns HTTP 201/200 JSON with escrow reference and `AWAITING_SELLER` status (or 403/400 without disclosing data). |
| getMerchantEscrows | clientId: String, clientSecret: String, filter: EscrowFilter | JSONResponse | public | U4.API (list). Authenticates the client via `ClientAccess.authenticateMerchantClient` and calls `EscrowControl.listEscrows(ctx, filter)` to return a JSON list of escrows originated by this client. |
| getMerchantEscrowById | clientId: String, clientSecret: String, escrowId: UUID | JSONResponse | public | U4.API (detail). Authenticates the client, verifies ownership via `ClientAccess.enforceSellerBindingAndScope(ctx, null, escrowId)`, calls `EscrowControl.getEscrowDetails(ctx, escrowId)`, and strips private dispute evidence and Admin audit data before serializing JSON. |

---

## 4.2.2.6 Class PaymentBoundary

**Description:** `PaymentBoundary` is the bidirectional integration boundary connecting EPS to the Partner Bank (mock) and Payment Gateway (mock) (B3, P1–P3, A5). Outbound, it dispatches transfer instructions (via `sendTransferInstruction`, called by `PaymentControl.requestFunding`, `instructRelease`, `instructRefund`, and `retryFailedTransfer`) and status queries (via `queryAttemptStatus`); inbound, it authenticates callbacks, builds `ProviderResult`, and invokes `PaymentControl` confirmation methods.

**Attributes:**

| Attribute | Datatype | Accessibility | Description |
| --- | --- | --- | --- |
| paymentControl | PaymentControl | private | Target controller invoked upon authenticated provider callbacks |
| bankMockEndpoint | String | private | Base URL of the Partner Bank mock endpoint |
| gatewayMockEndpoint | String | private | Base URL of the Payment Gateway mock endpoint |
| providerSecrets | Map\<String, String> | private | Keys/secrets used to authenticate inbound provider messages |

**Methods:**

| Method | Input | Output | Accessibility | Description |
| --- | --- | --- | --- | --- |
| sendTransferInstruction | attempt: PaymentAttempt | ProviderResult | public | Outbound B3, P2, P3, A5 (retry). Called by `PaymentControl` (`requestFunding`, `instructRelease`, `instructRefund`, `retryFailedTransfer`). Dispatches the full VND instruction (`FUND`, `RELEASE`, or `REFUND`) with `attempt.reference`, `attempt.provider` (`BANK` or `GATEWAY`), and `attempt.counterpartyRef` to the responsible mock and returns a normalized `ProviderResult` (or timeout result). |
| queryAttemptStatus | attempt: PaymentAttempt | ProviderResult | public | Outbound A5 (reconcile). Called by `PaymentControl.reconcileAttempt`. Queries the responsible mock provider for `attempt.reference` without moving money, authenticates the response, and returns a normalized `ProviderResult`. |
| onFundingCallback | rawHeaders: Map\<String, String>, payload: PaymentCallbackPayload | JSONResponse | public | Inbound P1. Authenticates via `verifyAndParseResult`, calls `PaymentControl.confirmFunding(result)`, and returns HTTP 200 (`APPLIED`/`DUPLICATE`/`KEPT_PENDING`) or HTTP 422 (`QUARANTINED`). |
| onReleaseCallback | rawHeaders: Map\<String, String>, payload: PaymentCallbackPayload | JSONResponse | public | Inbound P2 settlement. Authenticates the Partner Bank mock callback via `verifyAndParseResult`, calls `PaymentControl.confirmRelease(result)`, and returns HTTP acknowledgement. |
| onRefundCallback | rawHeaders: Map\<String, String>, payload: PaymentCallbackPayload | JSONResponse | public | Inbound P3 settlement. Authenticates the original provider callback via `verifyAndParseResult`, calls `PaymentControl.confirmRefund(result)`, and returns HTTP acknowledgement. |
| verifyAndParseResult | provider: PaymentProvider, rawHeaders: Map\<String, String>, payload: PaymentCallbackPayload | ProviderResult | private | Validates provider signature against `providerSecrets`, sets `ProviderResult.authenticated = true`, and maps fields into canonical `ProviderResult`. |