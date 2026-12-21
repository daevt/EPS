# Model package (4.2.1): đối chiếu với Storage (4.3) và Control (4.2.3)

Người soạn: Vinh (Model package). Ngày 02/12/2026. Gửi An (Storage), Hiền (Control), Phong (View).

Mục đích: để bảng/cột ở 4.3 và đặc tả lớp ở 4.2.1 khớp nhau (yêu cầu trong Google Sheet: model và storage phải khớp dữ liệu). Phần 1 là bảng đối chiếu lớp → bảng → cột, phần 2 là các điểm khác so với Hình 2 của Section 4.1, phần 3 là câu hỏi cần xác nhận.

Quy ước: tên cột = tên thuộc tính viết snake_case (`amountVnd` → `amount_vnd`). Kiểu: UUID → uuid, String → text, Boolean → boolean, Integer → integer, Long → bigint, DateTime → timestamptz. Enum lưu dạng text kèm CHECK. Số tiền là VND nguyên, không có cột currency (đúng Section 4.1.5).

## 1. Lớp → bảng → cột (gửi An)

### Account → bảng `accounts`

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| account_id | uuid | accountId: UUID | PK. Unique identifier of the account (primary key of accounts). |
| login_identifier | text | loginIdentifier: String | UNIQUE. E-mail-like login name, unique when compared without case. |
| display_name | text | displayName: String | Name shown to the counterpart and to the Admin. |
| password_hash | text | passwordHash: String | Salted one-way hash of the password. |
| role | text (enum, CHECK) | role: AccountRole | ORDINARY or ADMIN. |
| active | boolean | active: Boolean | False until the first MFA code is verified (U1) and after the account is disabled; only an active account can log in or be named as Seller. |
| mfa_enrolled | boolean | mfaEnrolled: Boolean | True once the first one-time code has been verified. |
| mfa_secret | text | mfaSecret: String | Encrypted MFA (TOTP) secret. |
| enrollment_ref | text | enrollmentRef: String | Reference of the pending MFA enrollment; null when no enrollment is pending. |
| enrollment_expires_at | timestamptz | enrollmentExpiresAt: DateTime | Time after which the pending enrollment is invalid; null when none is pending. |
| failed_login_count | integer | failedLoginCount: Integer | Consecutive failed login attempts since the last success. |
| locked_until | timestamptz | lockedUntil: DateTime | End of a temporary lock after too many failed logins; null when not locked. |
| payout_account_ref | text | payoutAccountRef: String | Simulated bank account reference of this user. |
| created_at | timestamptz | createdAt: DateTime | Time the account was created. |
| updated_at | timestamptz | updatedAt: DateTime | Time of the last change to the account. |

### Session → bảng `sessions`

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| session_id | uuid | sessionId: UUID | PK. Unique identifier of the session (primary key of sessions). |
| account_id | uuid | accountId: UUID | FK. Account that owns the session (foreign key to Account). |
| token_hash | text | tokenHash: String | UNIQUE. Hash of the session token held by the client. |
| created_at | timestamptz | createdAt: DateTime | Time the login completed. |
| expires_at | timestamptz | expiresAt: DateTime | Absolute expiry of the session (createdAt plus sessionTtl). |
| revoked_at | timestamptz | revokedAt: DateTime | Time of logout or forced revocation; null while the session has not been revoked. |

### MerchantClient → bảng `merchant_clients`

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| merchant_client_id | uuid | merchantClientId: UUID | PK. Unique identifier of the client (primary key of merchant_clients). |
| client_id | text | clientId: String | UNIQUE. Public client identifier sent with each API request; unique. |
| secret_hash | text | secretHash: String | Salted one-way hash of the client secret. |
| name | text | name: String | Display name of the Merchant / Marketplace. |
| bound_seller_id | uuid | boundSellerId: UUID | FK. Seller account this client acts for (foreign key to Account, ORDINARY and active). |
| active | boolean | active: Boolean | False when the client has been disabled; a disabled client cannot authenticate. |
| failed_auth_count | integer | failedAuthCount: Integer | Consecutive failed authentications since the last success. |
| blocked_until | timestamptz | blockedUntil: DateTime | End of a temporary block after too many failed authentications; null when not blocked. |
| created_at | timestamptz | createdAt: DateTime | Time the client was provisioned. |

### PolicyVersion → bảng `policy_versions`

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| policy_version_id | uuid | policyVersionId: UUID | PK. Unique identifier of the version (primary key of policy_versions). |
| version_number | integer | versionNumber: Integer | UNIQUE. Sequence number 1, 2, 3, . |
| goods_evidence_required | boolean | goodsEvidenceRequired: Boolean | True when a Delivery for a GOODS escrow must include evidence. |
| services_evidence_required | boolean | servicesEvidenceRequired: Boolean | True when a Delivery for a SERVICES escrow must include evidence. |
| change_reason | text | changeReason: String | Reason the Admin gave for publishing this version. |
| created_by | uuid | createdBy: UUID | Admin account that published the version; null for the initial version. |
| published_at | timestamptz | publishedAt: DateTime | Time the version was published. |

### Escrow → bảng `escrows`

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| escrow_id | uuid | escrowId: UUID | PK. Unique identifier of the escrow (primary key of escrows). |
| reference | text | reference: String | UNIQUE. Human-readable reference shown to users and Merchant clients; unique. |
| buyer_id | uuid | buyerId: UUID | FK. Buyer account (foreign key to Account). |
| seller_id | uuid | sellerId: UUID | FK. Seller account (foreign key to Account); always different from buyerId. |
| merchant_client_id | uuid | merchantClientId: UUID | FK. Merchant client that created the escrow through B1. |
| transaction_type | text (enum, CHECK) | transactionType: TransactionType | GOODS or SERVICES. |
| amount_vnd | bigint | amountVnd: Long | Full escrow amount in whole VND, greater than 0. |
| policy_version_id | uuid | policyVersionId: UUID | FK. Policy version that was in force at creation (foreign key to PolicyVersion). |
| goods_evidence_required | boolean | goodsEvidenceRequired: Boolean | Copy of the policy flag for GOODS taken at creation; never changes. |
| services_evidence_required | boolean | servicesEvidenceRequired: Boolean | Copy of the policy flag for SERVICES taken at creation; never changes. |
| seller_destination_ref | text | sellerDestinationRef: String | Seller's payout account reference copied at creation; destination of the release. |
| funding_provider | text (enum, CHECK) | fundingProvider: PaymentProvider | BANK or GATEWAY, set when funding is confirmed (P1); the refund goes back through it. |
| funding_source_ref | text | fundingSourceRef: String | Provider-confirmed source of the funds, set when funding is confirmed; destination of a refund. |
| status | text (enum, CHECK) | status: EscrowStatus | Current lifecycle status. |
| cancel_reason | text | cancelReason: String | Reason for cancellation, for example SELLER_REJECTED; null unless CANCELLED. |
| cancelled_by | text (enum, CHECK) | cancelledBy: PartyRole | BUYER or SELLER, whoever caused the cancellation; null unless CANCELLED. |
| version | integer | version: Integer | Counter increased on every status change; used to detect concurrent changes. |
| created_at | timestamptz | createdAt: DateTime | Time of creation (B1). |
| held_at | timestamptz | heldAt: DateTime | Time funding was confirmed; null before. |
| delivered_at | timestamptz | deliveredAt: DateTime | Time the delivery was recorded; null before. |
| closed_at | timestamptz | closedAt: DateTime | Time a terminal status was reached; null before. |
| updated_at | timestamptz | updatedAt: DateTime | Time of the last change. |

### Terms → bảng `escrows` (các cột terms gộp vào bảng escrows, theo Table 7)

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| escrow_id (PK/FK của escrows, chính là khóa của escrows) | uuid | escrowId: UUID | Escrow these terms belong to; identifies the Terms (one to one, so there is no separate termsId). |
| terms_deliverable | text | deliverable: String | Description of the goods or service to be delivered. |
| terms_acceptance_criteria | text | acceptanceCriteria: String | Criteria the Buyer applies when confirming acceptance. |
| terms_locked | boolean | locked: Boolean | True once the Seller has accepted. |
| terms_locked_at | timestamptz | lockedAt: DateTime | Time the terms were locked; null before. |

### Delivery → bảng `deliveries`

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| delivery_id | uuid | deliveryId: UUID | PK. Unique identifier of the delivery record (primary key of deliveries). |
| escrow_id | uuid | escrowId: UUID | FK. Escrow the delivery belongs to (at most one per escrow). |
| recorded_by | uuid | recordedBy: UUID | Seller account that recorded the delivery. |
| completion_note | text | completionNote: String | Seller's description of what was delivered or completed. |
| evidence_ref | text | evidenceRef: String | Reference to the stored evidence files (file name, type, size and content hash of each EvidenceFile); null when no evidence was attached. |
| recorded_at | timestamptz | recordedAt: DateTime | Time the delivery was recorded. |

### RefundProposal → bảng `refund_proposals`

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| proposal_id | uuid | proposalId: UUID | PK. Unique identifier (primary key of refund_proposals). |
| escrow_id | uuid | escrowId: UUID | FK. Escrow the proposal is about. |
| proposer_id | uuid | proposerId: UUID | FK. Account that made the proposal. |
| proposer_role | text (enum, CHECK) | proposerRole: PartyRole | BUYER or SELLER. |
| reason | text | reason: String | Reason given by the proposer. |
| status | text (enum, CHECK) | status: ProposalStatus | PENDING, WITHDRAWN, APPROVED, REJECTED or INVALIDATED. |
| responder_id | uuid | responderId: UUID | FK. Counterpart who accepted or rejected; null until then; never equal to proposerId. |
| responded_at | timestamptz | respondedAt: DateTime | Time of acceptance, rejection, withdrawal or invalidation; null while PENDING. |
| created_at | timestamptz | createdAt: DateTime | Time the proposal was made. |

### Dispute → bảng `disputes`

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| dispute_id | uuid | disputeId: UUID | PK. Unique identifier (primary key of disputes). |
| escrow_id | uuid | escrowId: UUID | FK. Escrow in dispute (one dispute per escrow). |
| opened_by | uuid | openedBy: UUID | Account that opened the dispute. |
| opener_role | text (enum, CHECK) | openerRole: PartyRole | BUYER or SELLER. |
| reason | text | reason: String | Reason given when the dispute was opened. |
| status | text (enum, CHECK) | status: DisputeStatus | OPEN or RESOLVED. |
| latest_revision | integer | latestRevision: Integer | Revision number of the newest Evidence; 0 while there is none. |
| admin_decision | text (enum, CHECK) | adminDecision: DisputeDecision | RELEASE or REFUND; null while OPEN. |
| decision_reason | text | decisionReason: String | Admin's rationale; null while OPEN. |
| decided_by | uuid | decidedBy: UUID | Admin account that decided; null while OPEN. |
| reviewed_revision | integer | reviewedRevision: Integer | Evidence revision the Admin had reviewed when deciding; null while OPEN. |
| opened_at | timestamptz | openedAt: DateTime | Time the dispute was opened. |
| resolved_at | timestamptz | resolvedAt: DateTime | Time of the decision; null while OPEN. |

### Evidence → bảng `dispute_evidences`

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| evidence_id | uuid | evidenceId: UUID | PK. Unique identifier (primary key of dispute_evidences). |
| dispute_id | uuid | disputeId: UUID | FK. Dispute the evidence belongs to. |
| author_id | uuid | authorId: UUID | FK. Account that submitted it. |
| author_role | text (enum, CHECK) | authorRole: PartyRole | BUYER or SELLER. |
| statement | text | statement: String | Explanation written by the author. |
| evidence_ref | text | evidenceRef: String | Reference to the stored files (file name, type, size and content hash of each EvidenceFile); null when none. |
| revision | integer | revision: Integer | Revision number, 1, 2, 3, . |
| submitted_at | timestamptz | submittedAt: DateTime | Time of submission. |

### PaymentAttempt → bảng `payment_attempts`

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| attempt_id | uuid | attemptId: UUID | PK. Unique identifier (primary key of payment_attempts). |
| reference | text | reference: String | UNIQUE. Stable EPS reference of the attempt, sent to the provider as the operation reference and shown to users as the query reference; unique. |
| escrow_id | uuid | escrowId: UUID | FK. Escrow the attempt belongs to. |
| direction | text (enum, CHECK) | direction: PaymentDirection | FUND, RELEASE or REFUND. |
| provider | text (enum, CHECK) | provider: PaymentProvider | BANK or GATEWAY. |
| amount_vnd | bigint | amountVnd: Long | Amount in whole VND; always the full escrow amount. |
| counterparty_ref | text | counterpartyRef: String | Destination of a release or refund, or the Buyer's debit account for a Bank funding; null for a Gateway funding. |
| status | text (enum, CHECK) | status: AttemptStatus | PENDING, UNKNOWN, SUCCEEDED or FAILED. |
| provider_ref | text | providerRef: String | Reference returned by the provider when the instruction is accepted; null before. |
| confirmed_source_ref | text | confirmedSourceRef: String | Source of the funds confirmed by the provider; set only for a successful funding. |
| retry_of_attempt_id | uuid | retryOfAttemptId: UUID | FK. Failed attempt this one retries; null for an original attempt. |
| retry_reason | text | retryReason: String | Admin's reason for the retry; set only when retryOfAttemptId is set. |
| initiated_by | uuid | initiatedBy: UUID | Account that triggered the attempt; null when the system did. |
| last_provider_message_id | text | lastProviderMessageId: String | Identifier of the last authenticated provider message applied; a message with the same identifier is a DUPLICATE and changes nothing. |
| discrepancy_flag | boolean | discrepancyFlag: Boolean | True when a provider result did not match the attempt (amount, destination, reference) or contradicted a final status; shown in the A5 list. |
| failure_code | text | failureCode: String | Provider's failure code for a FAILED attempt; null otherwise. |
| created_at | timestamptz | createdAt: DateTime | Time the attempt was stored. |
| dispatched_at | timestamptz | dispatchedAt: DateTime | Time the instruction was sent; null before. |
| finalized_at | timestamptz | finalizedAt: DateTime | Time SUCCEEDED or FAILED was recorded; null while not final. |

### AuditTrail → bảng `audit_trails`

| Cột | Kiểu | Thuộc tính | Ghi chú |
| --- | --- | --- | --- |
| event_id | bigint | eventId: Long | PK. Sequence number that gives strict chronological order (primary key of audit_trails). |
| occurred_at | timestamptz | occurredAt: DateTime | Time of the event. |
| actor_type | text (enum, CHECK) | actorType: ActorType | GUEST, ORDINARY, ADMIN, MERCHANT_CLIENT, PROVIDER or SYSTEM. |
| actor_id | text | actorId: String | Identifier of the actor; null for a Guest or the system. |
| action | text | action: String | Event type, for example ESCROW_CREATED, FUNDING_CONFIRMED, LOGIN_FAILED. |
| target_type | text | targetType: String | Kind of object affected, for example escrow, session, policy_version. |
| target_id | text | targetId: String | Identifier of the affected object. |
| escrow_id | uuid | escrowId: UUID | FK. Escrow the event relates to; null for events outside an escrow, such as login. |
| previous_state | text | previousState: String | State before the change; null when not applicable. |
| new_state | text | newState: String | State after the change; null when not applicable. |
| reason | text | reason: String | Reason given by the actor or the rule that applied; null when none. |
| correlation_id | text | correlationId: String | Operation or attempt reference that ties related events together. |
| details | text | details: String | Sanitized extra data as text; contains no secrets. |

### AnalyticsView → không có bảng

Tính từ `escrows`, `disputes`, `payment_attempts` khi Admin mở dashboard (đúng Section 4.1.5). Không cần cột nào.

Ràng buộc nên có ở mức bảng (gợi ý): `escrows`: buyer_id ≠ seller_id, amount_vnd > 0, status thuộc 10 trạng thái; `payment_attempts`: chỉ một attempt PENDING/UNKNOWN cho mỗi escrow, chỉ một attempt SUCCEEDED cho mỗi hướng FUND và mỗi payout, `direction = RELEASE` thì `provider = BANK`, `retry_of_attempt_id` và `retry_reason` đi cùng nhau; `refund_proposals`: tối đa một PENDING mỗi escrow, responder_id ≠ proposer_id; `disputes`: escrow_id UNIQUE; `dispute_evidences`: UNIQUE (dispute_id, revision); `policy_versions`: version_number UNIQUE; `audit_trails`: chỉ INSERT, không UPDATE/DELETE. Các ý này lấy từ Section 4.1 và từ bản MVP mẫu trên nhánh `sample_MVP` (implementation/specs/001-eps-mvp-escrow/data-model.md), dùng để tham khảo, không bắt buộc.

## 2. Khác so với Hình 2 của Section 4.1

| Hình 2 (4.1) | Model 4.2.1 | Lý do |
| --- | --- | --- |
| Escrow.escrowType | Escrow.transactionType | Trùng từ với Control (EscrowRequest.transactionType) |
| Escrow.policySnapshot (String) | policyVersionId + goodsEvidenceRequired + servicesEvidenceRequired | Snapshot cụ thể, đúng câu “policy is copied into the escrow” của 4.1.5 |
| Escrow.fundingSource | fundingProvider + fundingSourceRef | Hoàn tiền phải về đúng nhà cung cấp và nguồn ban đầu (U8, P3) |
| Escrow chỉ có 6 thuộc tính | thêm reference, buyerId, sellerId, merchantClientId, sellerDestinationRef, cancelReason, cancelledBy, version, các mốc thời gian | Control cần (B1, B2, S1, U4, B1.API); Hình 2 chỉ vẽ phần chính |
| Terms.termsId | bỏ; dùng escrowId | Terms nằm trong bảng escrows (Table 7), quan hệ 1–1 |
| Terms.locked (Boolean) | giữ locked, thêm lockedAt | Biết thời điểm khóa |
| PolicyVersion.versionId (Int) | policyVersionId (UUID) + versionNumber (Integer) | Control nói “version number”; khóa chính dùng UUID như các bảng khác |
| PolicyVersion.publishedAt | giữ; thêm changeReason, createdBy | A2 cần lý do và Admin thực hiện (audit) |
| MerchantClient.clientId (UUID) | merchantClientId (UUID) + clientId (String) | Control gọi authenticateMerchantClient(clientId: String, clientSecret); cần mã công khai tách khỏi khóa chính |
| Account.mfaEnrolled | giữ; thêm active, mfaSecret, enrollmentRef, enrollmentExpiresAt, failedLoginCount, lockedUntil, payoutAccountRef, displayName | Control: U1 tạo account chưa active, U2 khóa sau nhiều lần sai, destination của Seller (Control: instructRelease cần “Seller destination fixed at creation”) |
| Session.sessionId, expiresAt, revokedAt | thêm accountId, tokenHash, createdAt | Cần biết chủ phiên; lưu hash token, không lưu token |
| Delivery.completionNote, evidenceRef, recordedAt | thêm recordedBy | Biết Seller nào ghi |
| RefundProposal: proposalId, reason, status, createdAt | thêm escrowId, proposerId, proposerRole, responderId, respondedAt | Control: chỉ đối tác mới được phản hồi; phản hồi ≠ người đề xuất |
| Dispute: disputeId, status, adminDecision, decisionReason | thêm escrowId, openedBy, openerRole, reason, latestRevision, decidedBy, reviewedRevision, openedAt, resolvedAt | A1: quyết định gắn với revision đã xem; tránh quyết định trên bằng chứng cũ |
| Evidence: evidenceId, authorId, revision, submittedAt | thêm disputeId, authorRole, statement, evidenceRef | Nội dung bằng chứng |
| PaymentAttempt: attemptId, direction, provider, providerRef, status, retryOfAttemptId | thêm reference, escrowId, amountVnd, counterpartyRef, confirmedSourceRef, retryReason, initiatedBy, lastProviderMessageId, discrepancyFlag, failureCode, các mốc thời gian | Control: P1–P3, A5 (khớp số tiền/đích, nhận biết callback trùng, cờ lệch) |
| AuditTrail: eventId (UUID), actorId, action, targetType, targetId, occurredAt | eventId (Long); thêm actorType, escrowId, previousState, newState, reason, correlationId, details | Sắp xếp chính xác theo thứ tự; audit cần trạng thái trước/sau và mã tham chiếu thao tác |
| AnalyticsView: state, escrowCount, totalVnd | periodFrom, periodTo, transactionType, totals (List<StateTotal>), unresolvedAttemptCount, refreshedAt, simulatedLabel | Control A3 trả về cả kết quả theo nhóm, nhãn dữ liệu mô phỏng và số attempt chưa giải quyết |

## 3. Câu hỏi cần xác nhận

| Mã | Gửi | Câu hỏi / đề nghị |
| --- | --- | --- |
| M1 | An | Bảng ở 4.3 có dùng đúng các cột ở phần 1 không? Nếu An muốn ít cột hơn, nói để Vinh bỏ thuộc tính tương ứng khỏi 4.2.1 (và các phương thức dùng nó). |
| M2 | An | Terms gộp vào bảng `escrows` (Table 7) với cột `terms_deliverable`, `terms_acceptance_criteria`, `terms_locked`, `terms_locked_at`. Đồng ý không? Nếu An tách bảng `escrow_terms` thì Vinh sửa Terms cho có termsId. |
| M3 | An | Bằng chứng (Delivery và Evidence) chỉ lưu `evidence_ref` (text, danh sách tên file, loại, kích thước, hash). Table 7 không có bảng file riêng; An chốt giúp là lưu text/JSON trong cột này hay thêm bảng. |
| M4 | An, Hiền | MFA challenge của đăng nhập (AccessControl.verifyCredentials / verifyMfaChallenge: challengeId, hết hạn, dùng một lần) chưa có lớp hay bảng nào trong 4.1. Cần chốt: thêm bảng/lớp (ví dụ LoginChallenge) hay giữ trong bộ nhớ ngắn hạn. |
| M5 | An | `audit_trails.event_id` là bigint tăng dần (không phải UUID như Hình 2) để sắp xếp đúng thứ tự thời gian. Đồng ý? |
| M6 | An | Cột `last_provider_message_id` và `discrepancy_flag` trong `payment_attempts` thay cho bảng ghi tin nhắn nhà cung cấp (bản MVP mẫu có `provider_messages`, `reconciliation_flags`). Chỉ cần phát hiện callback trùng và đánh dấu lệch; nếu muốn nhật ký đầy đủ thì phải thêm lớp. |
| M7 | An | `accounts.payout_account_ref` giữ tài khoản ngân hàng mô phỏng của người dùng (Seller nhận tiền, Buyer bị trừ khi nạp bằng Bank). Bản MVP mẫu để ở bảng riêng `payout_destinations`; Section 4.1 Table 7 không có bảng này nên Vinh để trong accounts. |
| M8 | Hiền | `Account.registerFailedLogin` cần `lockDuration`, `MerchantClient.registerFailedAuth` cần `blockDuration`: thêm hai thuộc tính (Duration) vào AccessControl và ClientAccess nếu chưa có. |
| M9 | Hiền | Hiền đã ghi A8 (tên entity và 4 enum trạng thái) và A10 (kiểu trao đổi thuộc Control). Model dùng đúng các tên đó. Model thêm 4 enum: TransactionType, PaymentDirection (cùng giá trị ProviderResult.operation), PaymentProvider (cùng giá trị FundingMethod), ActorType. Ba enum AccountRole, PartyRole, DisputeDecision nằm ở 4.2.3. Hiền kiểm tra giúp có trùng tên không. |
| M10 | Hiền | Phương thức entity mà Control có thể gọi: `Escrow.getPartyRole/isPayoutReserved/isEvidenceRequired/setStatus`, `AuditTrail.append` (A2), `PaymentAttempt.markSucceeded/markFailed/createRetry`, `RefundProposal.approve/reject/withdraw/invalidate`, `Dispute.resolve/nextRevision`. Nếu Hiền cần thêm phương thức nào ở entity, báo Vinh. |
| M11 | Phong | View không gọi Model trực tiếp (4.1: Boundary chỉ gọi Control), nên View chỉ cần dùng tên enum trạng thái đúng: EscrowStatus (10 giá trị), AttemptStatus, ProposalStatus, DisputeStatus. |
| M12 | Cả nhóm | Hình 2 trong Section 4.1 nên thay bằng `EPS_Model_Package_Class_Diagram.drawio` (có đủ thuộc tính/phương thức/quan hệ) hoặc An vẽ lại theo bảng ở phần 2. |
