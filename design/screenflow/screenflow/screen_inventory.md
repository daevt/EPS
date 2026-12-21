# EPS screen flow

Section 4.5. Screen names, order and numbering follow Section 4.4 User Interface Design (screens 4.4.1.1 to 4.4.1.17). MerchantBoundary has no screens; PaymentBoundary is represented only by the mock provider, which has no screen.

## Screen inventory

| ID | Screen | Area | Boundary | Use cases | Entered from | Exits to | 4.4 section |
| --- | --- | --- | --- | --- | --- | --- | --- |
| SC-01 | Register Form | Public | AccountUI | U1 | SC-03 Register link | SC-02 | 4.4.1.1 |
| SC-02 | MFA Enrollment | Public | AccountUI | U1 | SC-01 | SC-06 (account active, session created) | 4.4.1.2 |
| SC-03 | Login Form | Public | LoginUI | U2 | Start; SC-05; SC-01 link | SC-04 | 4.4.1.3 |
| SC-04 | MFA Challenge Form | Public | LoginUI | U2 | SC-03 | SC-06 or SC-13 by role | 4.4.1.4 |
| SC-05 | Logout Menu and Confirmation | Account menu | AccountUI | U3 | Account menu (SC-06 to SC-12); sidebar (SC-13 to SC-17) | SC-03 | 4.4.1.5 |
| SC-06 | Escrow Workspace List View | Workspace | EscrowUI | U4 | SC-02; SC-04; SC-07 back | SC-07; SC-08 to SC-12 by state | 4.4.1.6 |
| SC-07 | Create Escrow Form | Workspace (Buyer) | EscrowUI | B1 | SC-06 | SC-08 | 4.4.1.7 |
| SC-08 | Escrow Detail: Terms Review and Cancel | Workspace | EscrowUI | U4, S1, B2 | SC-06; SC-07 | SC-09 (accepted); CANCELLED | 4.4.1.8 |
| SC-09 | Escrow Detail: Fund Escrow | Workspace (Buyer) | EscrowUI | B3, P1 | SC-06 (AWAITING_FUNDING) | SC-10 (HELD) | 4.4.1.9 |
| SC-10 | Escrow Detail: Delivery and Confirm Release | Workspace | EscrowUI | S2, B4, P2 | SC-06 (HELD or DELIVERED) | SC-11, SC-12 as alternatives; RELEASED | 4.4.1.10 |
| SC-11 | Escrow Detail: Full-Refund Proposal | Workspace | EscrowUI | U7, U8, P3 | SC-06 (HELD or DELIVERED) | SC-10; REFUNDED | 4.4.1.11 |
| SC-12 | Escrow Detail: Dispute and Evidence | Workspace | EscrowUI | U5, U6 | SC-06 (HELD or DELIVERED) | SC-13 (Admin decision) | 4.4.1.12 |
| SC-13 | Admin Dispute Resolution | Admin | AdminUI | A1 | SC-04 (Admin landing); sidebar | SC-14 to SC-17 by sidebar | 4.4.1.13 |
| SC-14 | Escrow Policy Configuration | Admin | AdminUI | A2 | Sidebar | Sidebar | 4.4.1.14 |
| SC-15 | Basic Analytics Dashboard | Admin | AdminUI | A3 | Sidebar | SC-17 (unresolved attempts link) | 4.4.1.15 |
| SC-16 | Audit Trail Viewer | Admin | AdminUI | A4 | Sidebar | Sidebar | 4.4.1.16 |
| SC-17 | Payment Reconciliation and Retry Console | Admin | AdminUI | A5 | Sidebar; SC-15 | Sidebar | 4.4.1.17 |

17 screens: 5 account and login, 7 escrow workspace, 5 admin.

## Use case to screen matching

| Use case | Name | Screens |
| --- | --- | --- |
| U1 | Register | SC-01, SC-02 |
| U2 | Login with MFA | SC-03, SC-04 |
| U3 | Logout | SC-05 |
| U4 | View/Track Escrows | SC-06, SC-08 |
| U4.API | View/Track Escrows (Merchant API) | Merchant API only; no screen (MerchantBoundary) |
| U5 | Open Dispute | SC-12 |
| U6 | Submit Dispute Evidence | SC-12 |
| U7 | Propose/Withdraw Full Refund | SC-11 |
| U8 | Accept/Reject Refund Proposal | SC-11 |
| B1 | Create Escrow | SC-07 |
| B1.API | Create Escrow (Merchant API) | Merchant API only; no screen (MerchantBoundary) |
| B2 | Cancel Unfunded Escrow | SC-08 |
| B3 | Fund Escrow | SC-09 |
| B4 | Confirm Acceptance and Request Release | SC-10 |
| S1 | Accept/Reject Escrow Terms | SC-08 |
| S2 | Record Delivery/Service Completion | SC-10 |
| A1 | Review and Resolve Dispute | SC-13 |
| A2 | Configure Escrow Policy Parameters | SC-14 |
| A3 | View Basic Analytics | SC-15 |
| A4 | View Audit Trail | SC-16 |
| A5 | Reconcile Pending Transactions/Retry Confirmed-Failed Transfers | SC-17 |
| P1 | Confirm Funding | SC-09 |
| P2 | Execute and Confirm Release | SC-10 |
| P3 | Execute and Confirm Refund | SC-11 |

## Screen availability by escrow state

| State or overlay | Buyer | Seller | Admin |
| --- | --- | --- | --- |
| AWAITING_SELLER | View; Cancel (SC-08) | Accept or reject terms (SC-08) | None |
| AWAITING_FUNDING | Fund (SC-09); Cancel (SC-08) | View | None |
| FUNDING_PENDING | View; Fund and Cancel disabled (SC-09 banner) | View | Query the same attempt (SC-17) |
| HELD | Propose refund (SC-11); Open dispute (SC-12) | Record delivery (SC-10); Propose refund (SC-11); Open dispute (SC-12) | None |
| DELIVERED | Confirm acceptance (SC-10); Propose refund (SC-11); Open dispute (SC-12) | Propose refund (SC-11); Open dispute (SC-12) | None |
| Overlay: refund proposal PENDING | Proposer: Withdraw. Counterparty: Accept or Reject (SC-11). Delivery recording and release disabled | Same, by proposer or counterparty role | None |
| Overlay: dispute OPEN | Submit evidence (SC-12); other actions disabled | Submit evidence (SC-12); other actions disabled | Review and decide (SC-13) |
| RELEASE_PENDING | View (SC-10 banner); no refund, dispute or cancel | View (SC-10 banner) | Query; Retry only after confirmed failure (SC-17) |
| REFUND_PENDING | View (SC-11 banner); no release, dispute or cancel | View (SC-11 banner) | Query; Retry only after confirmed failure (SC-17) |
| RELEASED, REFUNDED, CANCELLED | View only | View only | None |

## Flow diagrams

- `diagrams/SF_00_Overview.drawio` (4.5.1): Navigation overview
- `diagrams/SF_01_Registration.drawio` (4.5.2.1): Registration (U1)
- `diagrams/SF_02_Login_Logout.drawio` (4.5.2.2): Login with MFA and logout (U2, U3)
- `diagrams/SF_03_Creation_Terms.drawio` (4.5.2.3): Escrow creation and terms (B1, S1, B2)
- `diagrams/SF_04_Funding.drawio` (4.5.2.4): Funding (B3, P1)
- `diagrams/SF_05_Release.drawio` (4.5.2.5): Delivery, acceptance and release (S2, B4, P2)
- `diagrams/SF_06_Refund.drawio` (4.5.2.6): Full-refund proposal (U7, U8, P3)
- `diagrams/SF_07_Dispute.drawio` (4.5.2.7): Dispute and evidence (U5, U6)
- `diagrams/SF_08_Admin_Console.drawio` (4.5.2.8): Admin console navigation (A2, A3, A4)
- `diagrams/SF_09_Admin_Dispute.drawio` (4.5.2.9): Admin dispute resolution (A1)
- `diagrams/SF_10_Reconciliation.drawio` (4.5.2.10): Reconciliation and retry (A5)
