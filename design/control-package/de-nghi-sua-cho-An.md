# Đề nghị sửa Section 4.1 và sequence cho khớp Control package (D6)

Người gửi: Hiền (Control package). Ngày 01/12/2026. Gửi An.
Các đề nghị dưới đây chỉ cần làm nếu An đồng ý các giả định trong `gia-dinh-can-xac-nhan.md`. Mã A1–A10 trỏ tới file đó.

## 1. Sửa Section 4.1

| # | Chỗ cần sửa | Hiện tại | Đề nghị | Giả định |
|---|---|---|---|---|
| 1 | Hình 4 (Control package) | Vẽ bằng Mermaid, 30 phương thức không tham số | Thay bằng `EPS_Control_Package_Class_Diagram.drawio` (đã vẽ bằng draw.io, đủ chữ ký), hoặc An vẽ lại theo danh sách phương thức mới | A6, quy định nhóm dùng draw.io |
| 2 | Hình 4: mũi tên "logs U1", "logs U2-U3", "logs policy", "logs attempt", "logs lifecycle", "logs dispute" tới AuditControl | Ngụ ý Control ghi audit qua AuditControl | Bỏ các mũi tên này; ghi chú "mọi Control ghi entity AuditTrail, chỉ AuditControl đọc" | A2 |
| 3 | Bảng 4, cột Entities used của EscrowControl | Escrow, Terms, PolicyVersion, Delivery, RefundProposal, Dispute, AuditTrail | Thêm PaymentAttempt (B2–B4) và Evidence (U5 mở tranh chấp kèm bằng chứng) | — |
| 4 | Bảng 4, cột Entities used của DisputeControl | Dispute, Evidence, Escrow, AuditTrail | Thêm Terms (A1 xem điều khoản) | — |
| 5 | Mục 4.1.1 Dependency Rules | "Control checks the session, MFA and role…" | Thêm: "through AccessControl.authorizeRequest"; "only EscrowControl.applyTransition changes Escrow.status" | A3, A4 |
| 6 | Bảng 10 (Traceability) | Nói tên lớp khớp lifeline | Ghi rõ lifeline viết có dấu cách ("Escrow Control") và lifeline entity gộp ("Escrow + Attempt") | — |

## 2. Sửa sequence diagram (mục 3.4)

| # | View | Hiện tại | Đề nghị | Giả định |
|---|---|---|---|---|
| 1 | SD_B3_funding, thông điệp 2 | Escrow Control → Selected Funding Mock "Fund full VND amount" | Escrow Control → Payment Control (requestFunding) → Payment Boundary → mock | A1 |
| 2 | SD_B3_funding, thông điệp 4 | Selected Funding Mock → Escrow Control "P1: authenticated funding result" | Mock → Payment Boundary → Payment Control (confirmFunding); hoặc ghi "ref P1" | A1 |
| 3 | SD_A5_reconciliation, thông điệp 0 | Payment Control → Responsible Mock "Query original attempt" | Payment Control → Payment Boundary → mock | A7 |
| 4 | SD_A5_retry, thông điệp 6 | Payment Control → Responsible Mock "execute one linked retry" | Payment Control → Payment Boundary → mock | A7 |
| 5 | SD_A1_outcomes, thông điệp đầu | Dispute Control → Escrow + Dispute "Atomic RESOLVED + payout lock" | Giữ thông điệp tới Dispute; thêm Dispute Control → Escrow Control "applyTransition" cho phần payout lock | A4 |

Nếu không kịp sửa hình, có thể thêm một câu ở đầu mục 3.4: "Calls to provider mocks are shown directly for brevity; in the design they pass through PaymentControl and PaymentBoundary (Section 4.2.3)."

Chi tiết từng thông điệp và phương thức tương ứng: `truy-vet-sequence-method.md`.
