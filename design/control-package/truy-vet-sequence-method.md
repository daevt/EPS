# Bảng truy vết sequence → phương thức Control (D5)

Nguồn: `analysis/sequence_models.json` trên repo daevt/EPS (nhánh main, 57 view). Mỗi dòng là một thông điệp gọi tới lifeline «control», hoặc từ «control» gọi sang control, boundary hay mock. Thông điệp trả về và thông điệp tới entity không có dòng riêng; riêng các thông điệp đổi trạng thái escrow được liệt kê ở phần 2.

Kết quả: 45/45 thông điệp có phương thức tương ứng; 4 thông điệp lệch Section 4.1 (đánh dấu [lệch], xem de-nghi-sua-cho-An.md).

## 1. Thông điệp gọi Control

| View | # | Từ → tới | Nhãn trên sequence | Phương thức trong đặc tả 4.2.3 |
|---|---|---|---|---|
| U1 | 1 | Account UI → Account Control | Identifier, password, display name | AccountControl.createOrdinaryAccount (gọi private validateRegistration, runMfaEnrollment) |
| U2 | 1 | Login UI → Access Control | Authenticate human account | AccessControl.verifyCredentials |
| U3 | 1 | Account UI → Access Control | Invalidate current session | AccessControl.revokeSession |
| U3 | 10 | Account UI → Access Control | Retry original session revocation | AccessControl.revokeSession (gọi lại, cùng session token) |
| U4 | 1 | Escrow UI → Escrow Control | MFA session identity + request | AccessControl.authorizeRequest → EscrowControl.listEscrows / getEscrowDetails |
| U5 | 1 | Escrow UI → Escrow Control | MFA session identity + request | AccessControl.authorizeRequest → EscrowControl.openDispute |
| U6 | 1 | Escrow UI → Dispute Control | MFA session identity + request | AccessControl.authorizeRequest → DisputeControl.intakeEvidence |
| U7 | 1 | Escrow UI → Escrow Control | MFA session identity + request | AccessControl.authorizeRequest → EscrowControl.proposeRefund / withdrawRefund |
| U8 | 1 | Escrow UI → Escrow Control | MFA session identity + request | AccessControl.authorizeRequest → EscrowControl.respondRefundProposal |
| B1 | 1 | Escrow UI → Escrow Control | MFA session identity + request | AccessControl.authorizeRequest → EscrowControl.createEscrow |
| B2 | 1 | Escrow UI → Escrow Control | MFA session identity + request | AccessControl.authorizeRequest → EscrowControl.cancelUnfundedEscrow |
| B3 | 1 | Escrow UI → Escrow Control | MFA session identity + request | AccessControl.authorizeRequest → EscrowControl.initiateFunding |
| B4 | 1 | Escrow UI → Escrow Control | MFA session identity + request | AccessControl.authorizeRequest → EscrowControl.confirmAcceptance |
| S1 | 1 | Escrow UI → Escrow Control | MFA session identity + request | AccessControl.authorizeRequest → EscrowControl.acceptOrRejectTerms |
| S2 | 1 | Escrow UI → Escrow Control | MFA session identity + request | AccessControl.authorizeRequest → EscrowControl.recordDelivery |
| A1 | 1 | Admin UI → Dispute Control | MFA session identity + request | AccessControl.authorizeRequest → DisputeControl.listOpenDisputes, reviewLatestEvidence |
| A2 | 1 | Admin UI → Policy Control | MFA session identity + request | AccessControl.authorizeRequest → PolicyControl.getActivePolicyVersion |
| A2 | 6 | Admin UI → Policy Control | Boolean settings + reviewed version | PolicyControl.publishNewPolicyVersion |
| A3 | 1 | Admin UI → Analytics Control | MFA session identity + request | AccessControl.authorizeRequest → AnalyticsControl.aggregateRecordedStates |
| A4 | 1 | Admin UI → Audit Control | MFA session identity + request | AccessControl.authorizeRequest → AuditControl.queryMaskedReadOnlyEvents |
| A5 | 1 | Admin UI → Payment Control | MFA session identity + request | AccessControl.authorizeRequest → PaymentControl.listAttemptsForReconciliation |
| P1 | 1 | Payment Boundary → Payment Control | Authenticate result + correlate attempt | PaymentControl.confirmFunding (gọi private matchProviderResult) |
| P2 | 0 | B4 / A1 / A5 → Payment Control | Execute authorized full release | PaymentControl.instructRelease (gọi từ EscrowControl.confirmAcceptance, DisputeControl.resolveDispute; A5 dùng retryFailedTransfer) |
| P2 | 4 | Payment Control → Payment Boundary | Send Release; stable operation reference | PaymentBoundary.sendTransferInstruction (gọi bởi PaymentControl.instructRelease) |
| P2_settlement | 1 | Payment Boundary → Payment Control | Authenticate provider + correlate full result | PaymentControl.confirmRelease |
| P3 | 0 | U8 / A1 / A5 → Payment Control | Execute authorized full refund | PaymentControl.instructRefund (gọi từ EscrowControl.respondRefundProposal, DisputeControl.resolveDispute; A5 dùng retryFailedTransfer) |
| P3 | 4 | Payment Control → Payment Boundary | Send Refund; stable operation reference | PaymentBoundary.sendTransferInstruction (gọi bởi PaymentControl.instructRefund) |
| P3_settlement | 1 | Payment Boundary → Payment Control | Authenticate provider + correlate full result | PaymentControl.confirmRefund |
| B1.API | 1 | Merchant Boundary → Client Access | Verify separate Merchant credential | ClientAccess.authenticateMerchantClient, enforceSellerBindingAndScope |
| U4.API | 1 | Merchant Boundary → Client Access | Verify separate Merchant credential | ClientAccess.authenticateMerchantClient |
| A1_decision | 1 | Admin UI → Dispute Control | Submit final decision + reviewed revision | DisputeControl.resolveDispute |
| U1_enrollment | 4 | Account UI → Account Control | Verify current enrollment response | AccountControl.completeMfaEnrollment |
| U2_mfa | 3 | Login UI → Access Control | Verify current unconsumed challenge | AccessControl.verifyMfaChallenge (gọi private createSession) |
| B4_outcomes | 4 | Escrow Control → Payment Control | P2: full seller payout via Bank mock | PaymentControl.instructRelease |
| A5_reconciliation | 0 | Payment Control → Responsible Mock | Query original attempt; no money instruction | PaymentControl.reconcileAttempt → PaymentBoundary.queryAttemptStatus [lệch: sequence gọi thẳng mock, xem D6] |
| B1.API_authorized_request | 0 | Merchant Boundary → Escrow Control | B1 shared rules + Merchant association | EscrowControl.createEscrow (ctx của Merchant client) |
| U4.API_authorized_request | 0 | Merchant Boundary → Escrow Control | Apply U4 with originating-client scope | ClientAccess.enforceSellerBindingAndScope → EscrowControl.listEscrows / getEscrowDetails |
| A1_outcomes | 4 | Dispute Control → Payment Control | P2 release or P3 refund; full amount | PaymentControl.instructRelease / instructRefund |
| U4_tracking | 6 | Escrow UI → Escrow Control | Reauthorize and reread current state | EscrowControl.getEscrowDetails (gọi lại) |
| U8_accept_refund | 3 | Escrow Control → Payment Control | P3: full refund to original source | PaymentControl.instructRefund |
| B3_funding | 2 | Escrow Control → Selected Funding Mock | Fund full VND amount; stable references | PaymentControl.requestFunding → PaymentBoundary.sendTransferInstruction [lệch: sequence gọi thẳng mock, xem D6] |
| B3_funding | 4 | Selected Funding Mock → Escrow Control | P1: authenticated funding result | PaymentBoundary.onFundingCallback → PaymentControl.confirmFunding [lệch: sequence trả về EscrowControl, xem D6] |
| U4.API_outcomes | 6 | Merchant Boundary → Escrow Control | Reauthenticate / recheck client scope | ClientAccess.authenticateMerchantClient, enforceSellerBindingAndScope (gọi lại) |
| A5_retry | 4 | Admin UI → Payment Control | Retry same amount, recipient + direction | PaymentControl.retryFailedTransfer |
| A5_retry | 6 | Payment Control → Responsible Mock | P2/P3: execute one linked retry | PaymentBoundary.sendTransferInstruction (trong retryFailedTransfer) [lệch: sequence gọi thẳng mock, xem D6] |

## 2. Thông điệp đổi trạng thái escrow → applyTransition

Mọi chuyển trạng thái của Bảng 6 (Section 4.1.4) đều có trigger và lớp gọi tương ứng.

| View | # | Nhãn trên sequence | Phương thức | Lớp gọi |
|---|---|---|---|---|
| B1_outcomes | 2 | Create once; set AWAITING_SELLER | EscrowControl.applyTransition(CREATE) | EscrowControl |
| B2_outcomes | 1 | Atomic CANCELLED; disable funding | EscrowControl.applyTransition(BUYER_CANCEL) | EscrowControl |
| B4_outcomes | 1 | Atomic acceptance + RELEASE_PENDING lock | EscrowControl.applyTransition(BUYER_RELEASE) | EscrowControl |
| S1_outcomes | 1 | Freeze terms; set AWAITING_FUNDING | EscrowControl.applyTransition(SELLER_ACCEPT) | EscrowControl |
| S1_outcomes | 6 | CANCELLED; reason SELLER_REJECTED | EscrowControl.applyTransition(SELLER_REJECT) | EscrowControl |
| S2_outcomes | 1 | Save delivery/work record; set DELIVERED | EscrowControl.applyTransition(DELIVERY_RECORDED) | EscrowControl |
| P1_outcomes | 3 | Attempt FAILED; AWAITING_FUNDING | EscrowControl.applyTransition(FUNDING_FAILED) | PaymentControl |
| P2_outcomes | 1 | Atomic SUCCEEDED + RELEASED once | EscrowControl.applyTransition(RELEASE_CONFIRMED) | PaymentControl |
| P3_outcomes | 1 | Atomic SUCCEEDED + REFUNDED once | EscrowControl.applyTransition(REFUND_CONFIRMED) | PaymentControl |
| B1.API_authorized_request | 3 | Create once; AWAITING_SELLER | EscrowControl.applyTransition(CREATE) | EscrowControl |
| A1_outcomes | 1 | Atomic RESOLVED + payout lock + evidence closed | EscrowControl.applyTransition(DISPUTE_RELEASE / DISPUTE_REFUND) | DisputeControl |
| U8_accept_refund | 0 | Atomic APPROVED + REFUND_PENDING intent | EscrowControl.applyTransition(REFUND_AGREED) | EscrowControl |
| B3_funding | 0 | Reserve attempt; set FUNDING_PENDING | EscrowControl.applyTransition(FUND_REQUESTED) | EscrowControl |
| A5_outcomes | 8 | Attempt FAILED; AWAITING_FUNDING | EscrowControl.applyTransition(FUNDING_FAILED) | PaymentControl |
| P1_confirmed_receipt | 0 | Atomic attempt SUCCEEDED + HELD once | EscrowControl.applyTransition(FUNDING_CONFIRMED) | PaymentControl |
