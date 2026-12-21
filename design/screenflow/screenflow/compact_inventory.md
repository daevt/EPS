# EPS screen flow design

Proposed home: a new section of Chapter 4, English only. Sections 4.2 (Class Specification Design) and 4.3 (Data Storage Design) are already taken by Section 4.1, so use the next free number or insert it and renumber. It builds on the BCE packages of Section 4.1: AccountUI, LoginUI, EscrowUI and AdminUI are the human screens; MerchantBoundary has no screens (API only); PaymentBoundary is represented only by the mock provider page SC-15.

## Scope and assumptions

- Responsive, mobile-first: one layout that reflows; Admin tables become cards on small screens.
- One workspace shell for Buyer and Seller with a role filter on SC-10; a separate Admin shell. Roles are per escrow, never per account.
- Funding redirects to a simulated Bank or Gateway page (SC-15) with selectable outcomes: Success, Failed, Pending, Unknown. Returning from it never creates HELD.
- Actions on SC-12 are derived from escrow state, the viewer's role and the refund-proposal and dispute overlays. Every submit is rechecked server-side.
- Evidence is text and file-name or note metadata only. Status updates are manual refresh; no live push.
- Notifications are in-app (the Needs action filter on SC-10), not email.

## Screen inventory

| ID | Screen | Area | Boundary | Use cases | Entry from | Exits to | Wireframe |
| --- | --- | --- | --- | --- | --- | --- | --- |
| SC-01 | Login | Public | LoginUI | U2 | Start; SC-05; logout | SC-02 | WF_public.drawio |
| SC-02 | MFA Challenge | Public | LoginUI | U2 | SC-01 | SC-10 or SC-30 | WF_public.drawio |
| SC-03 | Register | Public | AccountUI | U1 | SC-01 link | SC-04 | WF_public.drawio |
| SC-04 | MFA Enrollment | Public | AccountUI | U1 | SC-03 | SC-05 | WF_public.drawio |
| SC-05 | Registration Success | Public | AccountUI | U1 | SC-04 | SC-01 | WF_public.drawio |
| SC-10 | My Escrows | Workspace | EscrowUI | U4 | SC-02; navigation | SC-11, SC-12 | WF_user.drawio |
| SC-11 | Create Escrow | Workspace (Buyer) | EscrowUI | B1 | SC-10 | SC-12 | WF_user.drawio |
| SC-12 | Escrow Detail | Workspace | EscrowUI | U4 hub for B2, B3, B4, S1, S2, U5, U7 | SC-10; notifications; provider return | SC-13 to SC-25 | WF_user.drawio |
| SC-13 | Review Proposed Terms | Workspace (Seller) | EscrowUI | S1 | SC-12 | SC-12 | WF_user.drawio |
| SC-14 | Fund Escrow | Workspace (Buyer) | EscrowUI | B3 | SC-12 | SC-15, or SC-12 if blocked | WF_user.drawio |
| SC-15 | Mock Provider Page | External mock | PaymentBoundary (simulated) | B3, P1 | SC-14 | SC-16 | WF_user.drawio |
| SC-16 | Funding Status | Workspace | EscrowUI | B3, U4, P1 | SC-15 return; SC-12 | SC-12 | WF_user.drawio |
| SC-17 | Record Delivery or Completion | Workspace (Seller) | EscrowUI | S2 | SC-12 | SC-12 | WF_user.drawio |
| SC-18 | Review and Confirm Acceptance | Workspace (Buyer) | EscrowUI | B4 | SC-12 | SC-19 | WF_user.drawio |
| SC-19 | Payment Status | Workspace | EscrowUI | U4, P2, P3 | SC-18, SC-22, SC-32; SC-12 | SC-12 | WF_user.drawio |
| SC-20 | Confirm Cancellation | Workspace (Buyer, modal) | EscrowUI | B2 | SC-12 | SC-12 | WF_user.drawio |
| SC-21 | Propose Full Refund | Workspace | EscrowUI | U7 | SC-12 | SC-12 | WF_user.drawio |
| SC-22 | Refund Proposal Response | Workspace (counterparty) | EscrowUI | U8 | SC-12; notification | SC-12, SC-19 | WF_user.drawio |
| SC-23 | Open Dispute | Workspace | EscrowUI | U5 | SC-12 | SC-24 | WF_user.drawio |
| SC-24 | Dispute Room | Workspace | EscrowUI | U5, U6 | SC-23; SC-12 | SC-25, SC-12 | WF_user.drawio |
| SC-25 | Submit Evidence | Workspace | EscrowUI | U6 | SC-24 | SC-24 | WF_user.drawio |
| SC-30 | Admin Dashboard | Admin | AdminUI | A3 | SC-02 | SC-31, SC-33, SC-34, SC-35 | WF_admin.drawio |
| SC-31 | Dispute Queue | Admin | AdminUI | A1 | SC-30 | SC-32 | WF_admin.drawio |
| SC-32 | Dispute Review and Decision | Admin | AdminUI | A1 | SC-31 | SC-19 | WF_admin.drawio |
| SC-33 | Policy Configuration | Admin | AdminUI | A2 | SC-30 | SC-30 | WF_admin.drawio |
| SC-34 | Audit Trail | Admin | AdminUI | A4 | SC-30 | SC-30 | WF_admin.drawio |
| SC-35 | Reconciliation Queue | Admin | AdminUI | A5 | SC-30; SC-32 | SC-36 | WF_admin.drawio |
| SC-36 | Attempt Detail and Retry | Admin | AdminUI | A5 | SC-35 | SC-35, SC-19 | WF_admin.drawio |

28 screens: 5 public, 16 workspace (including the mock provider page), 7 admin.

## Use case to screen matching

| Use case | Name | Screens |
| --- | --- | --- |
| U1 | Register | SC-03, SC-04, SC-05 |
| U2 | Login with MFA | SC-01, SC-02 |
| U3 | Logout | Header menu action on every signed-in screen; the result is SC-01 with a signed-out notice (SF_01) |
| U4 | View/Track Escrows | SC-10, SC-12, SC-16, SC-19 |
| U4.API | View/Track Escrows (Merchant API) | Merchant API only; no screen |
| U5 | Open Dispute | SC-12, SC-23, SC-24 |
| U6 | Submit Dispute Evidence | SC-24, SC-25 |
| U7 | Propose/Withdraw Full Refund | SC-12, SC-21 |
| U8 | Accept/Reject Refund Proposal | SC-22 |
| B1 | Create Escrow | SC-11 |
| B1.API | Create Escrow (Merchant API) | Merchant API only; no screen |
| B2 | Cancel Unfunded Escrow | SC-12, SC-20 |
| B3 | Fund Escrow | SC-12, SC-14, SC-15, SC-16 |
| B4 | Confirm Acceptance and Request Release | SC-12, SC-18 |
| S1 | Accept/Reject Escrow Terms | SC-12, SC-13 |
| S2 | Record Delivery/Service Completion | SC-12, SC-17 |
| A1 | Review and Resolve Dispute | SC-31, SC-32 |
| A2 | Configure Escrow Policy Parameters | SC-33 |
| A3 | View Basic Analytics | SC-30 |
| A4 | View Audit Trail | SC-34 |
| A5 | Reconcile Pending Transactions/Retry Confirmed-Failed Transfers | SC-35, SC-36 |
| P1 | Confirm Funding | SC-15, SC-16 |
| P2 | Execute and Confirm Release | SC-19 |
| P3 | Execute and Confirm Refund | SC-19 |

P1 has no screen of its own: it is the backend confirmation, and its outcomes are shown on SC-15 and SC-16. SC-12 is listed for the actions it launches (B2, B3, B4, S1, S2, U5, U7).

## SC-12 Escrow Detail: actions by state

| State or overlay | Buyer | Seller | Admin |
| --- | --- | --- | --- |
| AWAITING_SELLER | View; Cancel (SC-20) | Accept or reject terms (SC-13) | None |
| AWAITING_FUNDING | Fund (SC-14); Cancel (SC-20) | View | None |
| FUNDING_PENDING | View; Refresh. Fund and Cancel disabled | View; Refresh | Query the same attempt (SC-36) |
| HELD | Propose refund; Open dispute | Record delivery (SC-17); Propose refund; Open dispute | None |
| DELIVERED | Confirm acceptance (SC-18); Propose refund; Open dispute | Propose refund; Open dispute | None |
| Overlay: refund proposal PENDING | Proposer: Withdraw. Counterparty: Accept or Reject (SC-22). Both: Open dispute. Delivery recording and release disabled | Same as Buyer, by proposer or counterparty role | None |
| Overlay: dispute OPEN | Submit evidence (SC-25); all other actions disabled | Submit evidence (SC-25); all other actions disabled | Review and decide (SC-32) |
| RELEASE_PENDING | View; Refresh (SC-19). No refund, dispute or cancel | View; Refresh (SC-19) | Query; Retry only after confirmed failure (SC-36) |
| REFUND_PENDING | View; Refresh (SC-19). No release, dispute or cancel | View; Refresh (SC-19) | Query; Retry only after confirmed failure (SC-36) |
| RELEASED, REFUNDED, CANCELLED | View only | View only | None |

Disabled actions stay visible with the reason, so the user sees why an action is unavailable.

## Status and error messages

| Situation | Where | Message |
| --- | --- | --- |
| Funding PENDING | SC-12, SC-16 | Funding submitted. Waiting for the provider to confirm. Funds are not held yet. |
| Funding UNKNOWN | SC-12, SC-16 | Result unclear. Funding is not confirmed. You cannot fund again or cancel while it is unresolved. Reference: FA-77. |
| Funding confirmed failure | SC-12, SC-16 | The provider confirmed the payment failed and no money was taken. You can fund again or cancel. |
| Funds held | SC-12, SC-16 | Funds are held. Waiting for the seller to record delivery. |
| Payout PENDING or UNKNOWN | SC-12, SC-19 | Not confirmed yet. The amount stays reserved and no opposite payout can start. |
| Payout confirmed failure | SC-19, SC-36 | The provider confirmed no money moved. An Admin can retry in the same direction. |
| Refund proposal pending | SC-12 | Refund proposal pending. Delivery recording and release are paused. |
| Dispute open | SC-12, SC-24 | Dispute open. Release, refund and delivery are paused until an Admin decides. |
| Stale action | Any form | This escrow changed while you were on this page. Showing the current state. |
| Not found or not permitted | SC-12 | Escrow not found. (Same message for both, so nothing is disclosed.) |

## Flow diagrams

- `diagrams/SF_00_Overview.drawio`: Areas and entry points
- `diagrams/SF_01_Access.drawio`: Register, login with MFA, logout
- `diagrams/SF_02_Escrow_Journey.drawio`: Create, accept, fund, deliver, accept, release
- `diagrams/SF_03_Funding.drawio`: Funding through a mock provider, all P1 outcomes
- `diagrams/SF_04_Refund_Dispute.drawio`: Refund proposal and dispute
- `diagrams/SF_05_Admin.drawio`: Dashboard, dispute decision, policy, audit
- `diagrams/SF_06_Reconciliation.drawio`: Reconcile and retry

## Wireframes

- `wireframes/WF_public.drawio`: SC-01 to SC-05
- `wireframes/WF_user.drawio`: SC-10 to SC-25, with SC-12 shown in five states
- `wireframes/WF_admin.drawio`: SC-30 to SC-36

Each file has one draw.io page per screen. Pages use mobile width; SC-10, SC-12e and the admin pages also show desktop.

