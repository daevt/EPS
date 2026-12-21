# Control package (4.2.3): giả định cần nhóm xác nhận

Người soạn: Hiền (Control package). Ngày 01/12/2026.
Bản đặc tả 9 lớp đã viết theo Section 4.1. Ở những chỗ sequence diagram (mục 3.4) khác Section 4.1, thiết kế lớp theo Section 4.1 và cần mọi người xác nhận các điểm dưới đây. Nếu ai không đồng ý, báo lại để Hiền sửa trước khi ghép báo cáo.

## Trạng thái xác nhận (cập nhật 05/12/2026)

| Mã | Trạng thái | Còn chờ |
|---|---|---|
| A1 | Đã xác nhận: An đồng ý (05/12) | Không |
| A2 | Đã xác nhận: Vinh (04/12), An (05/12) | Không |
| A3 | Đã xác nhận: An đồng ý (05/12) | Không |
| A4 | Đã xác nhận: Vinh (04/12), An (05/12) | Không |
| A5 | Đã xác nhận: Vinh (04/12), An (05/12); Phong dùng tên không tiền tố trong View package | Không |
| A6 | Đã xác nhận: An đồng ý (05/12) | Không |
| A7 | Đã xác nhận: An đồng ý (05/12) | Không |
| A8 | Đã xác nhận: Vinh đồng ý (04/12), Model package 4.2.1 dùng đúng các tên này | Không |
| A9 | Đã xác nhận: An đồng ý (05/12) | Không |
| A10 | Đã xác nhận: Vinh (04/12), An (05/12); View package của Phong truyền AuthContext cho Control | Không |
| Đổi tên enum (mục 4) | Đã xác nhận: Vinh đồng ý (05/12), đã sửa đặc tả và sơ đồ | Không |
| Ai gọi authorizeRequest | Đã chốt (05/12): Boundary gọi, Control nhận ctx; đã bỏ thuộc tính accessControl ở 6 lớp Control | Không |
| MFA challenge (M4 của Vinh) | Đã chốt (05/12, An và Hiền): chỉ giữ trong bộ nhớ ngắn hạn của AccessControl, không có lớp Model hay bảng `login_challenges` | Không |

Đã thêm theo M8 của Vinh: `AccessControl.lockDuration: Duration` (truyền cho `Account.registerFailedLogin`) và `ClientAccess.blockDuration: Duration` (truyền cho `MerchantClient.registerFailedAuth`).

## 1. Giả định cần xác nhận

| Mã | Giả định đã dùng | Lý do | Cần ai xác nhận | Nếu đồng ý thì cần sửa gì |
|---|---|---|---|---|
| A1 | Nạp tiền (B3) đi qua PaymentControl: `EscrowControl.initiateFunding` gọi `PaymentControl.requestFunding`, PaymentControl gửi lệnh qua PaymentBoundary. | Luật 4.1: chỉ PaymentControl ra lệnh cho nhà cung cấp, qua PaymentBoundary. SD_B3_funding đang vẽ EscrowControl gọi thẳng "Selected Funding Mock". | An | Sửa SD_B3_funding: thêm lifeline Payment Control + Payment Boundary |
| A2 | Các Control ghi audit thẳng vào entity AuditTrail trong cùng giao dịch; AuditControl chỉ đọc (A4). | Khớp 25 sequence và câu "only AuditControl reads it" của 4.1. Hình 4 vẽ mũi tên "logs" tới AuditControl nhưng AuditControl không có hàm ghi. | An, Vinh | Hình 4: đổi mũi tên "logs" thành phụ thuộc tới entity AuditTrail. Vinh: AuditTrail cần phương thức thêm bản ghi (ví dụ `append`) |
| A3 | Thêm `AccessControl.authorizeRequest(sessionToken, requiredRole): AuthContext`, Boundary gọi trước khi gọi Control và truyền `AuthContext` (ctx) cho Control; Control không giữ tham chiếu AccessControl (chốt 05/12 cùng Phong, khớp 4.2.2). | Luật 4.1 yêu cầu kiểm tra phiên, MFA, vai trò cho mọi thao tác nhưng chưa có hàm nào làm việc này. | An | Thêm vào Hình 4 |
| A4 | `EscrowControl.applyTransition(escrow, trigger, actor)` là nơi duy nhất ghi Escrow.status. DisputeControl (A1) và PaymentControl (P1–P3, A5) gọi hàm này. | 4.1 giao state guard cho EscrowControl, nhưng SD_A1_outcomes cho DisputeControl tự ghi trạng thái. | An, Vinh | Vinh: Escrow chỉ cần thuộc tính status, không cần tự kiểm tra chuyển trạng thái |
| A5 | Tên lớp giữ như Section 4.1, không thêm tiền tố `C_` như báo cáo mẫu. | Khớp tên lifeline và 4.1. | Cả nhóm (Vinh, Phong cùng cách) | Nếu nhóm chọn tiền tố thì cả 3 package cùng đổi |
| A6 | Tách hoặc thêm phương thức so với Hình 4 (danh sách mục 2). | Sequence có các bước Hình 4 chưa có. | An | Cập nhật Hình 4 |
| A7 | A5 truy vấn trạng thái qua `PaymentBoundary.queryAttemptStatus`, không gọi thẳng mock. | Thống nhất với A1. SD_A5_reconciliation, SD_A5_retry đang gọi thẳng "Responsible Mock". | An | Sửa 2 sequence A5 |
| A8 | Tên entity và enum dùng theo 4.1: Account, Session, MerchantClient, PolicyVersion, Escrow, Terms, Delivery, RefundProposal, Dispute, Evidence, PaymentAttempt, AuditTrail, AnalyticsView; enum EscrowStatus, AttemptStatus, ProposalStatus, DisputeStatus. | Model package chưa có bản chốt. | Vinh | Báo Hiền nếu tên khác |
| A9 | Kiểm tra phạm vi Merchant cho U4.API do `ClientAccess.enforceSellerBindingAndScope` làm. | Hình 4 giao ClientAccess, sequence lại giao EscrowControl. | An | Không cần sửa hình |
| A10 | Các kiểu trao đổi (AuthContext, EscrowRequest, ProviderResult, ConfirmationOutcome…) định nghĩa trong phần mở đầu 4.2.3, không thuộc Model. | Chúng không được lưu trữ. | Vinh, Phong | Phong dùng đúng tên kiểu khi View gọi Control |

## 2. Khác biệt so với Hình 4 của Section 4.1

| Lớp | Hình 4 | Bản đặc tả |
|---|---|---|
| AccountControl | validateRegistration, createOrdinaryAccount, runMfaEnrollment | Giữ cả 3 (validateRegistration, runMfaEnrollment thành private); thêm completeMfaEnrollment |
| AccessControl | verifyCredentialsAndMfa, createSession, revokeSession | Tách verifyCredentialsAndMfa thành verifyCredentials + verifyMfaChallenge; createSession thành private; thêm authorizeRequest |
| EscrowControl | 10 phương thức | proposeOrWithdrawRefund tách thành proposeRefund + withdrawRefund; thêm listEscrows, getAllowedActions, applyTransition, checkParticipant, findRecordedResult |
| DisputeControl | intakeEvidence, reviewLatestEvidence, resolveDispute | Thêm listOpenDisputes |
| PaymentControl | confirmFunding, instructRelease, instructRefund, matchProviderResult, reconcileAndRetryFailed | reconcileAndRetryFailed tách thành reconcileAttempt + retryFailedTransfer; thêm requestFunding, confirmRelease, confirmRefund, listAttemptsForReconciliation; matchProviderResult thành private |
| PolicyControl | publishNewPolicyVersion | Thêm getActivePolicyVersion |
| AnalyticsControl | validateFilters, aggregateRecordedStates | validateFilters thành private |
| AuditControl | queryMaskedReadOnlyEvents | Thêm maskSensitiveFields (private) |
| ClientAccess | authenticateMerchantClient, enforceSellerBindingAndScope | Không đổi |

## 3. Bảng truy vết use case → Boundary → phương thức Control

Dùng để Phong (View) và Minh (interface spec) ghi đúng tên phương thức.

| Use case | Boundary (thao tác) | Phương thức Control |
|---|---|---|
| U1 Register | AccountUI.registerAccount, enrollMfa | AccountControl.createOrdinaryAccount, completeMfaEnrollment |
| U2 Login with MFA | LoginUI.submitCredentials, verifyMfaChallenge | AccessControl.verifyCredentials, verifyMfaChallenge |
| U3 Logout | AccountUI.logout | AccessControl.revokeSession |
| U4 View/Track Escrows | EscrowUI.viewTrackEscrows | EscrowControl.listEscrows, getEscrowDetails, getAllowedActions |
| U4.API | MerchantBoundary.queryEscrowApi | ClientAccess.authenticateMerchantClient, enforceSellerBindingAndScope → EscrowControl.listEscrows, getEscrowDetails |
| U5 Open Dispute | EscrowUI.openDispute | EscrowControl.openDispute |
| U6 Submit Dispute Evidence | EscrowUI.submitDisputeEvidence | DisputeControl.intakeEvidence |
| U7 Propose/Withdraw Full Refund | EscrowUI.proposeOrWithdrawRefund | EscrowControl.proposeRefund, withdrawRefund |
| U8 Accept/Reject Refund Proposal | EscrowUI.respondRefundProposal | EscrowControl.respondRefundProposal → PaymentControl.instructRefund |
| B1 Create Escrow | EscrowUI.createEscrow | EscrowControl.createEscrow → PolicyControl.getActivePolicyVersion |
| B1.API | MerchantBoundary.createEscrowApi | ClientAccess.authenticateMerchantClient, enforceSellerBindingAndScope → EscrowControl.createEscrow |
| B2 Cancel Unfunded Escrow | EscrowUI.cancelUnfunded | EscrowControl.cancelUnfundedEscrow |
| B3 Fund Escrow | EscrowUI.fundEscrow | EscrowControl.initiateFunding → PaymentControl.requestFunding |
| B4 Confirm Acceptance and Request Release | EscrowUI.confirmAcceptance | EscrowControl.confirmAcceptance → PaymentControl.instructRelease |
| S1 Accept/Reject Escrow Terms | EscrowUI.acceptOrRejectTerms | EscrowControl.acceptOrRejectTerms |
| S2 Record Delivery/Service Completion | EscrowUI.recordDelivery | EscrowControl.recordDelivery |
| A1 Review and Resolve Dispute | AdminUI.resolveDispute | DisputeControl.listOpenDisputes, reviewLatestEvidence, resolveDispute → EscrowControl.applyTransition, PaymentControl.instructRelease / instructRefund |
| A2 Configure Escrow Policy Parameters | AdminUI.configurePolicy | PolicyControl.getActivePolicyVersion, publishNewPolicyVersion |
| A3 View Basic Analytics | AdminUI.viewAnalytics | AnalyticsControl.aggregateRecordedStates |
| A4 View Audit Trail | AdminUI.viewAuditTrail | AuditControl.queryMaskedReadOnlyEvents |
| A5 Reconcile / Retry Failed Transfers | AdminUI.reconcileOrRetryTransfer | PaymentControl.listAttemptsForReconciliation, reconcileAttempt, retryFailedTransfer |
| P1 Confirm Funding | PaymentBoundary.onFundingCallback | PaymentControl.confirmFunding → EscrowControl.applyTransition |
| P2 Execute and Confirm Release | PaymentBoundary.onReleaseCallback (+ sendTransferInstruction) | PaymentControl.instructRelease, confirmRelease → EscrowControl.applyTransition |
| P3 Execute and Confirm Refund | PaymentBoundary.onRefundCallback (+ sendTransferInstruction) | PaymentControl.instructRefund, confirmRefund → EscrowControl.applyTransition |

Kiểm tra: đủ 22 use case cùng B1.API và U4.API; mỗi dòng có ít nhất một phương thức public.

## 4. Đối chiếu tên enum với Model package (M9 của Vinh, 04/12/2026)

Nguồn: `design/model-package/4.2.1-Model-Package-Class-Specification.md` trên nhánh `model-package` (commit 4975f1a), mục Enumerations.

Không có enum nào trùng tên mà khác giá trị. Ba enum AccountRole, PartyRole, DisputeDecision chỉ định nghĩa ở 4.2.3 và Model dùng lại đúng giá trị; bốn enum trạng thái giống nhau ở cả hai bên. Có ba chỗ trùng ý nghĩa và một chỗ dễ nhầm tên:

| Enum Model (4.2.1) | Chỗ tương ứng ở Control (4.2.3) | Vấn đề | Đề xuất |
|---|---|---|---|
| ActorType (GUEST, ORDINARY, ADMIN, MERCHANT_CLIENT, PROVIDER, SYSTEM) | Trường `AuthContext.actorType` (HUMAN, MERCHANT_CLIENT) | Cùng chữ "actorType" nhưng hai tập giá trị khác nhau. Người đọc dễ hiểu nhầm là cùng một enum. | Control đổi tên trường thành `AuthContext.callerType` với enum mới `CallerType` (HUMAN, MERCHANT_CLIENT). Khi ghi audit, Control chuyển sang ActorType (HUMAN + role ORDINARY/ADMIN thì ra ORDINARY/ADMIN). |
| PaymentProvider (BANK, GATEWAY) | `FundingMethod` (BANK, GATEWAY), dùng ở `EscrowControl.initiateFunding` và `PaymentControl.requestFunding` | Hai enum khác tên, cùng giá trị. | Bỏ FundingMethod, tham số `method` dùng kiểu PaymentProvider. |
| PaymentDirection (FUND, RELEASE, REFUND) | `ProviderResult.operation` (FUND, RELEASE, REFUND), chưa đặt tên kiểu | Cùng giá trị, Control chưa đặt tên kiểu. | Ghi kiểu của `ProviderResult.operation` là PaymentDirection. |
| TransactionType (GOODS, SERVICES) | `EscrowRequest.transactionType`, `AnalyticsFilter.transactionType` (GOODS, SERVICES), chưa đặt tên kiểu | Cùng giá trị, Control chưa đặt tên kiểu. | Ghi kiểu của hai trường này là TransactionType. |

Vinh đồng ý cả bốn đề xuất (05/12). Đã sửa đặc tả và sơ đồ: `FundingMethod` bỏ, `initiateFunding` và `requestFunding` nhận `method: PaymentProvider`; `ProviderResult.operation` có kiểu PaymentDirection; `EscrowRequest.transactionType` và `AnalyticsFilter.transactionType` có kiểu TransactionType; `AuthContext.actorType` đổi thành `callerType: CallerType` (HUMAN, MERCHANT_CLIENT), khi ghi audit Control chuyển sang ActorType.
