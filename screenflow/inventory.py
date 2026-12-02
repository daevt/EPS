"""Screen inventory data (screens, state-driven actions, messages) and the writer for screen_inventory.md."""

import re

SCREENS = [
    # id, name, area, boundary, use cases, entry from, exits to, wireframe file
    ("SC-01", "Login", "Public", "LoginUI", "U2", "Start; SC-05; logout", "SC-02", "WF_public"),
    ("SC-02", "MFA Challenge", "Public", "LoginUI", "U2", "SC-01", "SC-10 or SC-30", "WF_public"),
    ("SC-03", "Register", "Public", "AccountUI", "U1", "SC-01 link", "SC-04", "WF_public"),
    ("SC-04", "MFA Enrollment", "Public", "AccountUI", "U1", "SC-03", "SC-05", "WF_public"),
    ("SC-05", "Registration Success", "Public", "AccountUI", "U1", "SC-04", "SC-01", "WF_public"),
    ("SC-10", "My Escrows", "Workspace", "EscrowUI", "U4", "SC-02; navigation", "SC-11, SC-12", "WF_user"),
    ("SC-11", "Create Escrow", "Workspace (Buyer)", "EscrowUI", "B1", "SC-10", "SC-12", "WF_user"),
    ("SC-12", "Escrow Detail", "Workspace", "EscrowUI", "U4 hub for B2, B3, B4, S1, S2, U5, U7", "SC-10; notifications; provider return", "SC-13 to SC-25", "WF_user"),
    ("SC-13", "Review Proposed Terms", "Workspace (Seller)", "EscrowUI", "S1", "SC-12", "SC-12", "WF_user"),
    ("SC-14", "Fund Escrow", "Workspace (Buyer)", "EscrowUI", "B3", "SC-12", "SC-15, or SC-12 if blocked", "WF_user"),
    ("SC-15", "Mock Provider Page", "External mock", "PaymentBoundary (simulated)", "B3, P1", "SC-14", "SC-16", "WF_user"),
    ("SC-16", "Funding Status", "Workspace", "EscrowUI", "B3, U4, P1", "SC-15 return; SC-12", "SC-12", "WF_user"),
    ("SC-17", "Record Delivery or Completion", "Workspace (Seller)", "EscrowUI", "S2", "SC-12", "SC-12", "WF_user"),
    ("SC-18", "Review and Confirm Acceptance", "Workspace (Buyer)", "EscrowUI", "B4", "SC-12", "SC-19", "WF_user"),
    ("SC-19", "Payment Status", "Workspace", "EscrowUI", "U4, P2, P3", "SC-18, SC-22, SC-32; SC-12", "SC-12", "WF_user"),
    ("SC-20", "Confirm Cancellation", "Workspace (Buyer, modal)", "EscrowUI", "B2", "SC-12", "SC-12", "WF_user"),
    ("SC-21", "Propose Full Refund", "Workspace", "EscrowUI", "U7", "SC-12", "SC-12", "WF_user"),
    ("SC-22", "Refund Proposal Response", "Workspace (counterparty)", "EscrowUI", "U8", "SC-12; notification", "SC-12, SC-19", "WF_user"),
    ("SC-23", "Open Dispute", "Workspace", "EscrowUI", "U5", "SC-12", "SC-24", "WF_user"),
    ("SC-24", "Dispute Room", "Workspace", "EscrowUI", "U5, U6", "SC-23; SC-12", "SC-25, SC-12", "WF_user"),
    ("SC-25", "Submit Evidence", "Workspace", "EscrowUI", "U6", "SC-24", "SC-24", "WF_user"),
    ("SC-30", "Admin Dashboard", "Admin", "AdminUI", "A3", "SC-02", "SC-31, SC-33, SC-34, SC-35", "WF_admin"),
    ("SC-31", "Dispute Queue", "Admin", "AdminUI", "A1", "SC-30", "SC-32", "WF_admin"),
    ("SC-32", "Dispute Review and Decision", "Admin", "AdminUI", "A1", "SC-31", "SC-19", "WF_admin"),
    ("SC-33", "Policy Configuration", "Admin", "AdminUI", "A2", "SC-30", "SC-30", "WF_admin"),
    ("SC-34", "Audit Trail", "Admin", "AdminUI", "A4", "SC-30", "SC-30", "WF_admin"),
    ("SC-35", "Reconciliation Queue", "Admin", "AdminUI", "A5", "SC-30; SC-32", "SC-36", "WF_admin"),
    ("SC-36", "Attempt Detail and Retry", "Admin", "AdminUI", "A5", "SC-35", "SC-35, SC-19", "WF_admin"),
]

USE_CASES = {
    "U1": "Register", "U2": "Login with MFA", "U3": "Logout", "U4": "View/Track Escrows", "U4.API": "View/Track Escrows (Merchant API)",
    "U5": "Open Dispute", "U6": "Submit Dispute Evidence", "U7": "Propose/Withdraw Full Refund", "U8": "Accept/Reject Refund Proposal",
    "B1": "Create Escrow", "B1.API": "Create Escrow (Merchant API)", "B2": "Cancel Unfunded Escrow", "B3": "Fund Escrow",
    "B4": "Confirm Acceptance and Request Release", "S1": "Accept/Reject Escrow Terms", "S2": "Record Delivery/Service Completion",
    "A1": "Review and Resolve Dispute", "A2": "Configure Escrow Policy Parameters", "A3": "View Basic Analytics", "A4": "View Audit Trail",
    "A5": "Reconcile Pending Transactions/Retry Confirmed-Failed Transfers", "P1": "Confirm Funding", "P2": "Execute and Confirm Release", "P3": "Execute and Confirm Refund",
}
NO_SCREEN = {
    "U3": "Header menu action on every signed-in screen; the result is SC-01 with a signed-out notice (SF_01)",
    "U4.API": "Merchant API only; no screen",
    "B1.API": "Merchant API only; no screen",
}

NAMES = {s[0]: s[1] for s in SCREENS}


def screens_for(uc):
    """Screen IDs whose use-case column mentions the use case code."""
    return [s[0] for s in SCREENS if re.search(rf"(?<![\w.]){re.escape(uc)}(?![\w.])", s[4])]


def uncovered():
    return [u for u in USE_CASES if not screens_for(u) and u not in NO_SCREEN]


def sc(code, suffix=""):
    """Screen label 'SC-14 Fund Escrow'; the only place names are read from."""
    return f"{code}{suffix} {NAMES[code]}"


STATE_ACTIONS = [
    # state or overlay, Buyer, Seller, Admin
    ("AWAITING_SELLER", "View; Cancel (SC-20)", "Accept or reject terms (SC-13)", "None"),
    ("AWAITING_FUNDING", "Fund (SC-14); Cancel (SC-20)", "View", "None"),
    ("FUNDING_PENDING", "View; Refresh. Fund and Cancel disabled", "View; Refresh", "Query the same attempt (SC-36)"),
    ("HELD", "Propose refund; Open dispute", "Record delivery (SC-17); Propose refund; Open dispute", "None"),
    ("DELIVERED", "Confirm acceptance (SC-18); Propose refund; Open dispute", "Propose refund; Open dispute", "None"),
    ("Overlay: refund proposal PENDING", "Proposer: Withdraw. Counterparty: Accept or Reject (SC-22). Both: Open dispute. Delivery recording and release disabled", "Same as Buyer, by proposer or counterparty role", "None"),
    ("Overlay: dispute OPEN", "Submit evidence (SC-25); all other actions disabled", "Submit evidence (SC-25); all other actions disabled", "Review and decide (SC-32)"),
    ("RELEASE_PENDING", "View; Refresh (SC-19). No refund, dispute or cancel", "View; Refresh (SC-19)", "Query; Retry only after confirmed failure (SC-36)"),
    ("REFUND_PENDING", "View; Refresh (SC-19). No release, dispute or cancel", "View; Refresh (SC-19)", "Query; Retry only after confirmed failure (SC-36)"),
    ("RELEASED, REFUNDED, CANCELLED", "View only", "View only", "None"),
]

MESSAGES = [
    ("Funding PENDING", "SC-12, SC-16", "Funding submitted. Waiting for the provider to confirm. Funds are not held yet."),
    ("Funding UNKNOWN", "SC-12, SC-16", "Result unclear. Funding is not confirmed. You cannot fund again or cancel while it is unresolved. Reference: FA-77."),
    ("Funding confirmed failure", "SC-12, SC-16", "The provider confirmed the payment failed and no money was taken. You can fund again or cancel."),
    ("Funds held", "SC-12, SC-16", "Funds are held. Waiting for the seller to record delivery."),
    ("Payout PENDING or UNKNOWN", "SC-12, SC-19", "Not confirmed yet. The amount stays reserved and no opposite payout can start."),
    ("Payout confirmed failure", "SC-19, SC-36", "The provider confirmed no money moved. An Admin can retry in the same direction."),
    ("Refund proposal pending", "SC-12", "Refund proposal pending. Delivery recording and release are paused."),
    ("Dispute open", "SC-12, SC-24", "Dispute open. Release, refund and delivery are paused until an Admin decides."),
    ("Stale action", "Any form", "This escrow changed while you were on this page. Showing the current state."),
    ("Not found or not permitted", "SC-12", "Escrow not found. (Same message for both, so nothing is disclosed.)"),
]


def render():
    L = []
    a = L.append
    a("# EPS screen flow design\n")
    a("Proposed home: a new section of Chapter 4, English only. Sections 4.2 (Class Specification Design) and 4.3 (Data Storage Design) are already taken by Section 4.1, so use the next free number or insert it and renumber. It builds on the BCE packages of Section 4.1: AccountUI, LoginUI, EscrowUI and AdminUI are the human screens; MerchantBoundary has no screens (API only); PaymentBoundary is represented only by the mock provider page SC-15.\n")
    a("## Scope and assumptions\n")
    for t in ["Responsive, mobile-first: one layout that reflows; Admin tables become cards on small screens.",
              "One workspace shell for Buyer and Seller with a role filter on SC-10; a separate Admin shell. Roles are per escrow, never per account.",
              "Funding redirects to a simulated Bank or Gateway page (SC-15) with selectable outcomes: Success, Failed, Pending, Unknown. Returning from it never creates HELD.",
              "Actions on SC-12 are derived from escrow state, the viewer's role and the refund-proposal and dispute overlays. Every submit is rechecked server-side.",
              "Evidence is text and file-name or note metadata only. Status updates are manual refresh; no live push.",
              "Notifications are in-app (the Needs action filter on SC-10), not email."]:
        a(f"- {t}")
    a("\n## Screen inventory\n")
    a("| ID | Screen | Area | Boundary | Use cases | Entry from | Exits to | Wireframe |")
    a("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in SCREENS:
        a("| " + " | ".join(r[:7]) + f" | {r[7]}.drawio |")
    a(f"\n{len(SCREENS)} screens: 5 public, 16 workspace (including the mock provider page), 7 admin.\n")
    a("## Use case to screen matching\n")
    a("| Use case | Name | Screens |")
    a("| --- | --- | --- |")
    for u, n in USE_CASES.items():
        sc_list = screens_for(u)
        a(f"| {u} | {n} | " + (", ".join(sc_list) if sc_list else NO_SCREEN[u]) + " |")
    a("\nP1 has no screen of its own: it is the backend confirmation, and its outcomes are shown on SC-15 and SC-16. SC-12 is listed for the actions it launches (B2, B3, B4, S1, S2, U5, U7).\n")
    a("## SC-12 Escrow Detail: actions by state\n")
    a("| State or overlay | Buyer | Seller | Admin |")
    a("| --- | --- | --- | --- |")
    for r in STATE_ACTIONS:
        a("| " + " | ".join(r) + " |")
    a("\nDisabled actions stay visible with the reason, so the user sees why an action is unavailable.\n")
    a("## Status and error messages\n")
    a("| Situation | Where | Message |")
    a("| --- | --- | --- |")
    for r in MESSAGES:
        a("| " + " | ".join(r) + " |")
    a("\n## Flow diagrams\n")
    for n, t in [("SF_00_Overview", "Areas and entry points"), ("SF_01_Access", "Register, login with MFA, logout"),
                 ("SF_02_Escrow_Journey", "Create, accept, fund, deliver, accept, release"), ("SF_03_Funding", "Funding through a mock provider, all P1 outcomes"),
                 ("SF_04_Refund_Dispute", "Refund proposal and dispute"), ("SF_05_Admin", "Dashboard, dispute decision, policy, audit"),
                 ("SF_06_Reconciliation", "Reconcile and retry")]:
        a(f"- `diagrams/{n}.drawio`: {t}")
    a("\n## Wireframes\n")
    a("- `wireframes/WF_public.drawio`: SC-01 to SC-05")
    a("- `wireframes/WF_user.drawio`: SC-10 to SC-25, with SC-12 shown in five states")
    a("- `wireframes/WF_admin.drawio`: SC-30 to SC-36")
    a("\nEach file has one draw.io page per screen. Pages use mobile width; SC-10, SC-12e and the admin pages also show desktop.\n")
    return "\n".join(L) + "\n"