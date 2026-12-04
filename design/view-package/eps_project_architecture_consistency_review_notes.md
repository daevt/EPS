# EPS Project – Architecture & Consistency Review Notes

This document summarizes the inconsistencies, cross-chapter/diagram discrepancies, and architectural limitations identified through a cross-review of:
1. **EPS Final Report** (Chapters 1 – 3.5)
2. **Model Package Class Specification** (Section 4.2.1)
3. **View (Boundary) Package Class Specification** (Section 4.2.2)
4. **Control Package Class Specification & Sequence Traceability Matrix** (Section 4.2.3 & `truy-vet-sequence-method.md`)

The team should review and resolve these items before final submission.

---

## 1. Internal Inconsistencies Across Documents & Diagrams (Action Required)

| No. | Location | Issue / Discrepancy Description | Recommended Resolution |
| :--- | :--- | :--- | :--- |
| **1.1** | Cover Page (`EPS_Report.pdf`) | The cover page states the system name as *"Escrow Payment System (IPS)"* (using the incorrect acronym **IPS** instead of **EPS**), whereas the entire report uses **EPS**. | Correct the acronym on the cover page to *"Escrow Payment System (EPS)"*. |
| **1.2** | Section 4.2.1 (Model) vs. Section 4.2.3 (Control) | In Section 4.2.1.13, `AnalyticsView.unresolvedAttemptCount` explicitly counts attempts in `PENDING`, `UNKNOWN`, or `FAILED` statuses. However, Section 4.2.3.8 (`AnalyticsControl`) refers broadly to *"unresolved payment attempts"* without specifying whether `FAILED` is included. Additionally, Section 4.2.1 Overview states *"Setters are not listed either"*, while `Escrow.setStatus` is listed as a package-private mutator. | Clarify in Section 4.2.3.8 that `unresolvedAttemptCount` aggregates `PENDING`, `UNKNOWN`, and `FAILED` attempts, and note in Section 4.2.1 Overview that `Escrow.setStatus` is an explicit package-private transition writer rather than a generic public setter. |
| **1.3** | Section 4.2.1 (Draft Note M5) vs. Section 4.2.3.2 (`AccessControl`) | `AccessControl` issues a short-lived, single-use `MfaChallenge` (`challengeId`, expiry, consumed state) during two-step login (`U2`), but Section 4.1 and Section 4.2.1 do not define a persistent entity or database table for it. | Explicitly document in Section 4.2.1 / Section 4.3 whether `MfaChallenge` is stored in a dedicated table (`mfa_challenges`) or an in-memory/short-lived token store to guarantee single-use replay protection. |
| **1.4** | Section 4.2.1.7 (`Delivery`) & 4.2.1.10 (`Evidence`) vs. Section 4.2.3 | `Delivery` and `Evidence` store `evidenceRef: String`, whereas `EscrowControl.recordDelivery` and `DisputeControl.intakeEvidence` accept `List<EvidenceFile>` (`fileName`, `contentType`, `sizeBytes`, `contentHash`). | Define the exact serialization format of `evidenceRef` in Section 4.3 (Data Storage Design)—e.g., a JSON array of `EvidenceFile` descriptors—so the mapping between Control value objects and Entity columns is unambiguous. |
| **1.5** | Section 4.2.3 (Overview vs. Method Signatures) | Section 4.2.3 Overview states: *"Every state-changing method takes an `operationRef`."* However, `EscrowControl.acceptOrRejectTerms` (`S1`) omits `operationRef: String` even though Use Case `S1` and `SD S1` require idempotent handling for repeated identical responses. | Add `operationRef: String` to `EscrowControl.acceptOrRejectTerms` (and `EscrowUI.handleRespondTerms`), or refine the Overview rule to specify that transactional escrow commands take `operationRef` while `S1`/`A2` rely on state/version guards. |
| **1.6** | Section 4.2.2 vs. Section 4.2.3 (`AuthContext` & `sellerIdentifier` Mapping) | Public Control methods expect `ctx: AuthContext` (created by `AccessControl.authorizeRequest` or `ClientAccess.authenticateMerchantClient` at the Boundary), yet `EscrowControl` (4.2.3.4) still declares `private accessControl: AccessControl` with the description *"Checks the session and role of human callers"*. Furthermore, `EscrowRequest` passes `sellerIdentifier: String`, whereas `ClientAccess.enforceSellerBindingAndScope` expects `sellerId: UUID`. | Standardize the flow: Boundaries invoke `AccessControl` / `ClientAccess` to produce `AuthContext` and pass `ctx` to Controls. Update `ClientAccess.enforceSellerBindingAndScope` to accept `sellerIdentifier: String` (or resolve `sellerIdentifier` to `Account.accountId` inside `EscrowControl.createEscrow` before checking binding). |
| **1.7** | Section 3.4 (Sequence Diagrams) vs. Section 4.2.1–4.2.3 | Sequence traceability (`truy-vet-sequence-method.md`) flags 4 discrepancies against Section 4.1/4.2.3:<br>(a) `SD_B3_funding` depicts `EscrowControl` calling the mock provider directly instead of routing through `PaymentControl.requestFunding` and `PaymentBoundary.sendTransferInstruction`.<br>(b) `SD_A5_reconciliation` and `SD_A5_retry` depict `PaymentControl` calling the mock directly instead of via `PaymentBoundary`.<br>(c) Legacy sequence diagrams include explicit log calls to `AuditControl` and use the `C_` class prefix. | Update `SD_B3_funding`, `SD_A5_reconciliation`, and `SD_A5_retry` so all external provider traffic passes through `PaymentBoundary`, remove the `C_` prefix across all UML diagrams, and ensure `AuditTrail.append` is shown within the same transaction. |

---

## 2. Business & Architectural Limitations (Recommended for Limitations / Future Work)

* **Scope Gap Between Vision (Chapters 1–2) and Academic MVP (Chapters 3–4):**
  Chapters 1 and 2 outline commercial features such as multi-currency support with FX conversion, milestone-based payouts, KYC/AML verification, Logistics API integration, and platform commission fees ($0.5\%$–$1.5\%$). Chapters 3 and 4 strictly scope the system down to an Academic MVP supporting only whole VND amounts (`Long`), zero fees, single-payout lifecycles, and mock Bank/Gateway adapters. Add a brief bridging note at the start of Chapter 4 (Section 4.1) explicitly confirming that the detailed design adheres strictly to the MVP boundaries established in Chapter 3.

* **Rigid Contract Terms (No Amendment or Extension Workflow):**
  Contract terms (`Terms`) are fixed upon escrow creation (`B1`) and permanently locked once accepted by the Seller (`S1`). The system does not support modifying deliverables or extending deadlines. If an error occurs prior to funding, the Buyer must cancel the escrow (`B2`) and create a new one.

* **Binary Settlement Outcomes (No Partial Refund / Split Payout):**
  Both mutual refund proposals (`U7`/`U8`) and Admin dispute rulings (`A1`) enforce a binary outcome: $100\%$ `RELEASE` to the Seller or $100\%$ `REFUND` to the Buyer. Partial refunds or split settlements (e.g., $20\%$ refund for minor defects, $80\%$ release to Seller) are outside the current MVP scope.

* **Limited Merchant API Coverage:**
  The Merchant REST API (`MerchantBoundary`) currently exposes only escrow creation (`B1.API`) and status lookup (`U4.API`). Buyers and Sellers must still log into the EPS Web UI manually to accept/reject terms (`S1`), initiate funding (`B3`), and confirm acceptance (`B4`).

* **Absence of Automated Background Polling for `UNKNOWN` Attempts:**
  Payment attempts that time out or miss a provider callback transition to `UNKNOWN` and remain unresolved until an Admin manually triggers reconciliation (`A5`). Introducing a scheduled background worker (cron job) to periodically invoke `PaymentBoundary.queryAttemptStatus` after `resultWaitTimeout` is recommended for production readiness.