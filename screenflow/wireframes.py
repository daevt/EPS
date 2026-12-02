"""Low-fidelity wireframes: a small widget engine plus one draw.io page per key screen (public, user, admin files)."""
import math
from xml.sax.saxutils import escape as _esc

from inventory import sc


def escape(t):
    return _esc(t, {'"': "&quot;"})

FONT, TEXT = "Helvetica", "#243447"
BASE = f"html=1;whiteSpace=wrap;fontFamily={FONT};fontSize=12;fontColor={TEXT};"
TONES = {"info": ("#dae8fc", "#6c8ebf"), "warn": ("#fff2cc", "#d6b656"), "neutral": ("#f5f5f5", "#666666")}
M, D = 360, 980
MOB, DESK = "Mobile, 360 px wide", "Desktop, 980 px wide"
VND = "25,000,000 VND"


def rich(lines):
    parts = [escape(t) for t in lines]
    if parts:
        parts[0] = "&lt;b&gt;" + parts[0] + "&lt;/b&gt;"
    return "&lt;br&gt;".join(parts)


class WPage:
    def __init__(self, name, title):
        self.name, self.title, self.cells = name, title, []

    def cell(self, x, y, w, h, value="", style=""):
        c = {"id": f"w{len(self.cells) + 1}", "x": x, "y": y, "w": w, "h": h, "v": value, "s": BASE + style}
        self.cells.append(c)
        return c

    def notes(self, x, lines, y=70, w=320):
        text = "&lt;b&gt;Notes&lt;/b&gt;&lt;br&gt;" + "&lt;br&gt;".join("• " + escape(t) for t in lines)
        h = 28 + sum(math.ceil(len(t) * 6.3 / (w - 20)) * 16 + 4 for t in lines)
        self.cell(x, y, w, h, text, "align=left;verticalAlign=top;spacing=8;rounded=1;arcSize=4;dashed=1;fillColor=#f5f5f5;strokeColor=#666666;")

    def to_xml(self):
        body = [f'<mxCell id="title" value="{escape(self.title)}" style="text;html=1;align=left;fontFamily={FONT};fontSize=16;fontStyle=1;fontColor={TEXT};" vertex="1" parent="1"><mxGeometry x="40" y="14" width="900" height="26" as="geometry"/></mxCell>']
        for c in self.cells:
            body.append(f'<mxCell id="{c["id"]}" value="{c["v"] if c["v"].startswith(("&lt;", "&amp;")) else escape(c["v"])}" style="{c["s"]}" vertex="1" parent="1"><mxGeometry x="{c["x"]}" y="{c["y"]}" width="{c["w"]}" height="{c["h"]}" as="geometry"/></mxCell>')
        return (f'<diagram id="{escape(self.name)}" name="{escape(self.name)}"><mxGraphModel grid="1" gridSize="10" background="#ffffff" page="1" pageWidth="1654" pageHeight="1169">'
                f'<root><mxCell id="0"/><mxCell id="1" parent="0"/>{"".join(body)}</root></mxGraphModel></diagram>')


class Screen:
    def __init__(self, page, x, w, frame=True, top=70, pad=12, label=""):
        self.p, self.x, self.w, self.top = page, x, w, top
        self.x0, self.cw = x + pad, w - 2 * pad
        self.y = top + (10 if frame else 0)
        self.fr = page.cell(x, top, w, 0, "", "rounded=1;arcSize=2;fillColor=#ffffff;strokeColor=#666666;strokeWidth=2;") if frame else None
        if label:
            page.cell(x, top - 26, w, 20, label, "strokeColor=none;fillColor=none;align=left;fontStyle=2;fontSize=11;")

    def end(self):
        if self.fr:
            self.fr["h"] = self.y - self.top + 4
        return self.y

    def _lines(self, t, w=None, cw=6.3):
        return max(1, math.ceil(len(t) * cw / ((w or self.cw) - 16)))

    def sp(self, h=8):
        self.y += h

    def bar(self, title, left="", right=""):
        p = self.p
        p.cell(self.x, self.top, self.w, 44, "", "fillColor=#f5f5f5;strokeColor=#666666;")
        p.cell(self.x + 8, self.top + 8, 90, 28, left, "strokeColor=none;fillColor=none;align=left;")
        p.cell(self.x + 90, self.top + 8, self.w - 180, 28, title, "strokeColor=none;fillColor=none;align=center;fontStyle=1;fontSize=14;")
        p.cell(self.x + self.w - 98, self.top + 8, 90, 28, right, "strokeColor=none;fillColor=none;align=right;")
        self.y = self.top + 56

    def h(self, t):
        self.p.cell(self.x0, self.y, self.cw, 24, t, "strokeColor=none;fillColor=none;align=left;fontStyle=1;fontSize=14;")
        self.y += 28

    def text(self, t, gap=8):
        h = self._lines(t) * 16 + 4
        self.p.cell(self.x0, self.y, self.cw, h, t, "strokeColor=none;fillColor=none;align=left;verticalAlign=top;")
        self.y += h + gap

    def field(self, label, value="", tall=False):
        self.p.cell(self.x0, self.y, self.cw, 16, label, "strokeColor=none;fillColor=none;align=left;fontSize=11;fontColor=#666666;")
        h = 62 if tall else 32
        self.p.cell(self.x0, self.y + 18, self.cw, h, value, "rounded=1;arcSize=8;align=left;verticalAlign=" + ("top" if tall else "middle") + ";spacingLeft=8;spacingTop=6;fillColor=#ffffff;strokeColor=#666666;")
        self.y += 18 + h + 10

    def select(self, label, value):
        self.field(label, value + "   ▾")

    def radio(self, label, options, sel=0):
        self.p.cell(self.x0, self.y, self.cw, 16, label, "strokeColor=none;fillColor=none;align=left;fontSize=11;fontColor=#666666;")
        self.y += 18
        for i, o in enumerate(options):
            self.p.cell(self.x0, self.y, self.cw, 24, ("◉  " if i == sel else "○  ") + o, "strokeColor=none;fillColor=none;align=left;")
            self.y += 26
        self.y += 6

    def check(self, t, on=False):
        h = self._lines(t) * 16 + 8
        self.p.cell(self.x0, self.y, self.cw, h, ("☑  " if on else "☐  ") + t, "strokeColor=none;fillColor=none;align=left;verticalAlign=top;")
        self.y += h + 6

    def btn(self, t, kind="primary"):
        st = {"primary": "fillColor=#dae8fc;strokeColor=#6c8ebf;fontStyle=1;",
              "secondary": "fillColor=#ffffff;strokeColor=#6c8ebf;",
              "disabled": "fillColor=#f5f5f5;strokeColor=#b3b3b3;fontColor=#999999;dashed=1;"}[kind]
        h = self._lines(t, cw=6.8) * 16 + 20
        self.p.cell(self.x0, self.y, self.cw, h, t, "rounded=1;arcSize=30;align=center;" + st)
        self.y += h + 8

    def banner(self, tone, t):
        fill, stroke = TONES[tone]
        h = self._lines(t) * 16 + 16
        self.p.cell(self.x0, self.y, self.cw, h, t, f"rounded=1;arcSize=8;align=left;spacingLeft=8;fillColor={fill};strokeColor={stroke};")
        self.y += h + 8

    def kv(self, rows):
        for k, v in rows:
            n = self._lines(v, self.cw * .58)
            h = n * 16 + 6
            self.p.cell(self.x0, self.y, self.cw * .4, h, k, "strokeColor=none;fillColor=none;align=left;verticalAlign=top;fontColor=#666666;")
            self.p.cell(self.x0 + self.cw * .42, self.y, self.cw * .58, h, v, "strokeColor=none;fillColor=none;align=left;verticalAlign=top;")
            self.y += h
        self.y += 8

    def card(self, title, sub, chip=""):
        self.p.cell(self.x0, self.y, self.cw, 56, rich([title, sub]), "rounded=1;arcSize=8;align=left;verticalAlign=middle;spacingLeft=10;fillColor=#ffffff;strokeColor=#666666;")
        if chip:
            cw = len(chip) * 6.6 + 18
            self.p.cell(self.x0 + self.cw - cw - 8, self.y + 8, cw, 20, chip, "rounded=1;arcSize=50;fillColor=#f5f5f5;strokeColor=#666666;fontSize=11;")
        self.y += 64

    def chips(self, items, active=0):
        x = self.x0
        for i, t in enumerate(items):
            w = len(t) * 7.6 + 26
            fill, stroke = ("#dae8fc", "#6c8ebf") if i == active else ("#ffffff", "#b3b3b3")
            self.p.cell(x, self.y, w, 26, t, f"rounded=1;arcSize=50;fillColor={fill};strokeColor={stroke};")
            x += w + 8
        self.y += 36

    def stat(self, label, value):
        self.p.cell(self.x0, self.y, self.cw, 66, rich([value, label]).replace("&lt;b&gt;", "&lt;b style=&quot;font-size:18px&quot;&gt;"), "rounded=1;arcSize=8;align=left;spacingLeft=10;fillColor=#ffffff;strokeColor=#666666;")
        self.y += 74

    def table(self, headers, rows, widths):
        x = self.x0
        for hd, f in zip(headers, widths):
            self.p.cell(x, self.y, self.cw * f, 26, hd, "align=left;spacingLeft=6;fontStyle=1;fillColor=#f5f5f5;strokeColor=#666666;")
            x += self.cw * f
        self.y += 26
        for r in rows:
            x = self.x0
            for c, f in zip(r, widths):
                self.p.cell(x, self.y, self.cw * f, 28, c, "align=left;spacingLeft=6;fillColor=#ffffff;strokeColor=#b3b3b3;")
                x += self.cw * f
            self.y += 28
        self.y += 10

    def steps(self, items):
        for t in items:
            self.p.cell(self.x0, self.y, self.cw, 20, "●  " + t, "strokeColor=none;fillColor=none;align=left;")
            self.y += 22
        self.y += 6

    def cols(self, fractions, *fns):
        gap = 14
        total, x, ys = self.cw - gap * (len(fractions) - 1), self.x0, []
        for f, fn in zip(fractions, fns):
            sub = Screen(self.p, x, total * f, frame=False, top=self.y, pad=0)
            fn(sub)
            ys.append(sub.y)
            x += total * f + gap
        self.y = max(ys)


def mobile(name, title, build, notes=None, x=40):
    p = WPage(name, title)
    s = Screen(p, x, M, label=MOB)
    build(s)
    s.end()
    if notes:
        p.notes(x + M + 40, notes)
    return p


def desktop_sidebar(s, items, active):
    def side(c):
        for i, t in enumerate(items):
            c.btn(t, "primary" if i == active else "secondary")
    return side


# ---------------------------------------------------------------- public
def public_pages():
    def login(s):
        s.bar("EPS Escrow")
        s.banner("neutral", "Simulation only: synthetic VND, no real money.")
        s.field("Login identifier", "name@example.com")
        s.field("Password", "••••••••")
        s.btn("Continue")
        s.text("New here? Create an account")
        s.banner("info", "After logout: \"You have been signed out.\"")

    def mfa(s):
        s.bar("Verify it is you", left="‹ Login")
        s.text("Enter the code from your enrolled MFA factor.")
        s.field("MFA code", "123456")
        s.btn("Verify")
        s.banner("warn", "Variant: code invalid, expired or already used. Try again or restart login.")

    def reg(s):
        s.bar("Create account", left="‹ Login")
        s.field("Display name", "")
        s.field("Login identifier", "")
        s.field("Password", "")
        s.check("I have read the simulation notice")
        s.text("Admin and Merchant accounts cannot be registered here.")
        s.btn("Register")

    def enr(s):
        s.bar("Set up MFA")
        s.text("Add the factor with the setup key, then confirm with a code.")
        s.card("Setup key", "[QR / key placeholder]")
        s.field("Confirmation code", "")
        s.btn("Confirm enrollment")
        s.banner("warn", "Variant: challenge invalid or expired. The account stays inactive; start enrollment again.")

    def ok(s):
        s.bar("Registration complete")
        s.banner("info", "Your account is ready. Log in with your password and MFA code.")
        s.btn("Go to login")

    return [
        mobile(sc("SC-01"), sc("SC-01") + " (U2)", login, ["Unknown, inactive or wrong credentials all show the same generic failure.", "Merchant client credentials are never accepted for human login."]),
        mobile(sc("SC-02"), sc("SC-02") + " (U2)", mfa, ["No escrow or admin feature is reachable before this step succeeds.", "Role is read from the account; the user cannot choose Buyer, Seller or Admin."]),
        mobile(sc("SC-03"), sc("SC-03") + " (U1)", reg, ["Duplicate identifier: clear conflict message, no duplicate account.", "Buyer or Seller is chosen per escrow, not at registration."]),
        mobile(sc("SC-04"), sc("SC-04") + " (U1)", enr, ["Abandoned enrollment leaves the account inactive and unusable for escrows."]),
        mobile(sc("SC-05"), sc("SC-05") + " (U1)", ok, ["Registration alone does not start a session."]),
    ]


# ---------------------------------------------------------------- user
def detail_head(s, state, role, rows=None):
    s.bar("Escrow E-1042", left="‹ My escrows")
    s.chips([state, role], 0)
    s.kv(rows or [("Counterparty", "Seller: seller01"), ("Type", "GOODS"), ("Amount", VND), ("Policy", "GOODS: evidence optional (v3)")])


def user_pages():
    P = []

    def home_m(s):
        s.bar("My escrows", right="Logout")
        s.chips(["All", "As Buyer", "As Seller"], 0)
        s.chips(["Active", "Needs action", "Closed"], 1)
        s.card("E-1042 · Laptop", "Buyer · " + VND, "DELIVERED")
        s.card("E-1051 · Design work", "Seller · 8,000,000 VND", "AWAITING_SELLER")
        s.card("E-1060 · Camera", "Buyer · 12,000,000 VND", "FUNDING_PENDING")
        s.btn("New escrow")

    def home_d(s):
        s.bar("EPS Escrow", right="Account · Logout")

        def side(c):
            c.btn("My escrows")
            c.btn("New escrow", "secondary")
            c.btn("Logout", "secondary")

        def main(c):
            c.chips(["All", "As Buyer", "As Seller"], 0)
            c.table(["Ref", "Title", "Type", "Your role", "Amount (VND)", "State", "Next action"],
                    [["E-1042", "Laptop", "GOODS", "Buyer", "25,000,000", "DELIVERED", "Review delivery"],
                     ["E-1051", "Design work", "SERVICES", "Seller", "8,000,000", "AWAITING_SELLER", "Respond to terms"],
                     ["E-1060", "Camera", "GOODS", "Buyer", "12,000,000", "FUNDING_PENDING", "Wait / refresh"]],
                    [.1, .17, .12, .12, .16, .18, .15])
        s.cols([.2, .8], side, main)

    p = WPage(sc("SC-10"), sc("SC-10") + " (U4)")
    a = Screen(p, 40, M, label=MOB); home_m(a); a.end()
    b = Screen(p, 440, D, label=DESK); home_d(b); b.end()
    p.notes(440, ["One shell for Buyer and Seller; the role filter only narrows the list.", "Only escrows where the account is a participant are listed.", "Admin has a separate shell; Merchant clients have no screens (API only)."], y=b.y + 30, w=520)
    P.append(p)

    def create(s):
        s.bar("New escrow", left="‹ Back")
        s.field("Seller (login identifier)", "seller01")
        s.select("Type", "GOODS")
        s.field("Amount (whole VND)", "25,000,000")
        s.field("Deliverable", "Laptop, model X, sealed", tall=True)
        s.field("Acceptance criteria", "Works, matches listing", tall=True)
        s.banner("info", "Evidence policy v3: GOODS optional, SERVICES required.")
        s.banner("neutral", "Funding opens only after the seller accepts.")
        s.btn("Create escrow")

    P.append(mobile(sc("SC-11"), sc("SC-11") + " (B1)", create, ["Rejected without saving: self-trade, inactive seller, non-positive amount, missing terms.", "Repeating the same request returns the original escrow.", "Merchant-created escrows use the same terms; the Buyer still funds and accepts here."]))

    def d_fund(s):
        detail_head(s, "AWAITING_FUNDING", "You are the Buyer")
        s.banner("info", "Seller accepted. Fund the full amount to start.")
        s.btn("Fund escrow")
        s.btn("Cancel escrow", "secondary")
        s.h("Payment attempts")
        s.text("None yet. (After a failed attempt: \"Provider confirmed failure, no money taken. Fund again or cancel.\")")

    P.append(mobile(sc("SC-12", "a") + ": Buyer, AWAITING_FUNDING", sc("SC-12") + ": Buyer, AWAITING_FUNDING", d_fund, ["Actions come from state, role and overlays, never from the last screen the user saw.", "Every action is rechecked on submit; a stale page shows the current state."]))

    def d_unknown(s):
        detail_head(s, "FUNDING_PENDING", "You are the Buyer")
        s.banner("warn", "Result unclear. Funding is not confirmed. You cannot fund again or cancel while it is unresolved.")
        s.btn("Fund escrow (unavailable)", "disabled")
        s.btn("Cancel escrow (unavailable)", "disabled")
        s.btn("Refresh status", "secondary")
        s.h("Payment attempts")
        s.card("FA-77 · Funding · Bank mock", "Reference FA-77 · 2026-12-01 10:14", "UNKNOWN")

    P.append(mobile(sc("SC-12", "b") + ": Buyer, FUNDING_PENDING", sc("SC-12") + ": FUNDING_PENDING, attempt UNKNOWN", d_unknown, ["PENDING shows \"Waiting for the provider to confirm. Funds are not held yet.\"", "Only an Admin query (A5) or a verified callback can resolve it."]))

    def d_held(s):
        detail_head(s, "HELD", "You are the Seller")
        s.banner("info", "Funds are held. Record the delivery or completion.")
        s.btn("Record delivery")
        s.btn("Propose full refund", "secondary")
        s.btn("Open dispute", "secondary")
        s.h("Timeline")
        s.steps(["Created", "Seller accepted", "Funded and held"])

    P.append(mobile(sc("SC-12", "c") + ": Seller, HELD", sc("SC-12") + ": Seller, HELD", d_held, ["With a PENDING refund proposal: Record delivery is disabled, the counterparty sees Review proposal.", "With an OPEN dispute: only Submit evidence remains."]))

    def d_prop(s):
        detail_head(s, "DELIVERED", "You are the Buyer")
        s.banner("warn", "Refund proposal pending from the Seller. Delivery and release are paused.")
        s.btn("Review proposal")
        s.btn("Confirm acceptance (paused)", "disabled")
        s.btn("Open dispute", "secondary")

    P.append(mobile(sc("SC-12", "d") + ": Buyer, DELIVERED with proposal", sc("SC-12") + ": DELIVERED with PENDING refund proposal", d_prop, ["Opening a dispute invalidates the pending proposal.", "The proposer sees Withdraw instead of Review proposal."]))

    def d_desk(s):
        s.bar("Escrow E-1042", left="‹ My escrows", right="Logout")

        def left(c):
            c.chips(["DELIVERED", "You are the Buyer"], 0)
            c.kv([("Seller", "seller01"), ("Type", "GOODS"), ("Amount", VND), ("Acceptance criteria", "Works, matches listing")])
            c.h("Seller completion")
            c.text("Delivered 2026-11-30, tracking TRK-889. Evidence: photo of parcel.")
            c.h("Timeline")
            c.steps(["Created", "Seller accepted", "Funded and held", "Delivery recorded"])

        def right(c):
            c.h("Actions")
            c.btn("Confirm acceptance and release")
            c.btn("Propose full refund", "secondary")
            c.btn("Open dispute", "secondary")
            c.h("Payment attempts")
            c.card("FA-77 · Funding · Bank mock", "Confirmed 2026-11-29", "SUCCEEDED")

        s.cols([.62, .38], left, right)

    p = WPage(sc("SC-12", "e") + ": Desktop, DELIVERED", sc("SC-12") + ": Buyer, DELIVERED (desktop)")
    s = Screen(p, 40, D, label=DESK); d_desk(s); s.end()
    p.notes(40, ["Two columns on desktop; the actions panel moves under the summary on mobile."], y=s.y + 30, w=520)
    P.append(p)

    def terms(s):
        s.bar("Review terms", left="‹ Back")
        s.banner("info", "Review every term. Accepting locks them.")
        s.kv([("Buyer", "buyer01"), ("Type", "SERVICES"), ("Amount", "8,000,000 VND"), ("Deliverable", "Logo design, 3 concepts"), ("Criteria", "Source files delivered"), ("Evidence", "Required (policy v3)")])
        s.field("Reason (optional when rejecting)", "")
        s.btn("Accept terms")
        s.btn("Reject", "secondary")

    P.append(mobile(sc("SC-13"), sc("SC-13") + " (S1)", terms, ["Accepting moves the escrow to AWAITING_FUNDING; rejecting cancels it (SELLER_REJECTED).", "A stale response (buyer cancelled) shows the current status."]))

    def fund(s):
        s.bar("Fund escrow", left="‹ Back")
        s.kv([("Escrow", "E-1042"), ("Amount", VND), ("Terms", "Locked by seller")])
        s.radio("Payment method", ["Partner Bank (mock)", "Payment Gateway (mock)"])
        s.check("I accept the captured terms, including terms created by a Merchant")
        s.banner("info", "You will be sent to a simulated provider. Funds count as held only after EPS verifies the provider result.")
        s.btn("Pay " + VND)

    P.append(mobile(sc("SC-14"), sc("SC-14") + " (B3)", fund, ["A repeated click returns the same pending attempt, not a new one.", "Blocked with the current state when an attempt is unresolved."]))

    def prov(s):
        s.bar("Simulated Partner Bank")
        s.banner("neutral", "Simulation only. This page is outside EPS.")
        s.kv([("Reference", "FA-77"), ("Amount", VND), ("Merchant", "EPS escrow E-1042")])
        s.radio("Simulated outcome", ["Success", "Failed, no money taken", "Pending", "Unknown (timeout)"])
        s.btn("Submit and return to EPS")

    P.append(mobile(sc("SC-15"), sc("SC-15") + " (B3, P1)", prov, ["Drives the demo of every P1 outcome.", "The Gateway variant looks the same with a different provider name."]))

    def fstat(s):
        s.bar("Funding status")
        s.banner("warn", "PENDING: Funding submitted. Waiting for the provider. Funds are not held yet.")
        s.banner("warn", "UNKNOWN: Result unclear. Not confirmed. No second funding or cancellation. Ref FA-77.")
        s.banner("info", "HELD: Funds confirmed and held (" + VND + ").")
        s.banner("info", "FAILED: Provider confirmed failure; no money taken. Fund again or cancel.")
        s.btn("Refresh status")
        s.btn("Back to escrow", "secondary")

    P.append(mobile(sc("SC-16"), sc("SC-16") + " (B3, P1)", fstat, ["The four banners are variants; only one shows at a time.", "Returning from the provider page is not proof of payment."]))

    def deliver(s):
        s.bar("Record delivery", left="‹ Back")
        s.kv([("Type", "GOODS"), ("Deliverable", "Laptop, model X")])
        s.field("Completion statement", "", tall=True)
        s.field("Delivery information or work reference", "")
        s.field("Evidence (required for SERVICES)", "Attach file name or note")
        s.btn("Record delivery")
        s.banner("warn", "Variant: required evidence is missing. Completion was not recorded.")

    P.append(mobile(sc("SC-17"), sc("SC-17") + " (S2)", deliver, ["Evidence rule comes from the policy snapshot taken at creation.", "A stale form (refund proposal or dispute appeared) shows the current status."]))

    def accept(s):
        s.bar("Confirm acceptance", left="‹ Back")
        s.kv([("Completion", "Delivered, TRK-889"), ("Criteria", "Works, matches listing"), ("Evidence", "Parcel photo")])
        s.check("The goods or service meet the acceptance criteria")
        s.banner("warn", "Releases the full " + VND + " to the Seller. This cannot be undone.")
        s.btn("Confirm acceptance and release")
        s.btn("Propose full refund", "secondary")
        s.btn("Open dispute", "secondary")

    P.append(mobile(sc("SC-18"), sc("SC-18") + " (B4)", accept, ["Delivery alone never releases money; elapsed time never counts as acceptance."]))

    def pay(s):
        s.bar("Payment status", left="‹ Back")
        s.banner("warn", "Release not confirmed yet. The amount stays reserved for the Seller; no refund or dispute can start.")
        s.card("RA-12 · Release · Bank mock", "Linked retry of RA-11", "UNKNOWN")
        s.card("RA-11 · Release · Bank mock", "Confirmed failure, no money moved", "FAILED")
        s.btn("Refresh status", "secondary")

    P.append(mobile(sc("SC-19"), sc("SC-19") + " (U4, P2, P3)", pay, ["Shows RELEASED or REFUNDED only after provider confirmation.", "Same layout for refunds, with the original funding provider."]))

    def cancel(s):
        s.h("Cancel this escrow?")
        s.text("No money has been collected. This cannot be undone; changed terms need a new escrow.")
        s.field("Reason (optional)", "")
        s.btn("Cancel escrow")
        s.btn("Keep escrow", "secondary")

    p = WPage(sc("SC-20"), sc("SC-20") + " (B2), modal")
    s = Screen(p, 40, 320, label="Modal over SC-12"); cancel(s); s.end()
    p.notes(400, ["Not offered while a funding result is pending or unknown.", "A repeated cancellation returns CANCELLED."])
    P.append(p)

    def refund(s):
        s.bar("Propose full refund", left="‹ Back")
        s.kv([("Amount", VND + " (full)"), ("Goes to", "Original funding source (Bank mock)")])
        s.field("Reason", "", tall=True)
        s.banner("warn", "While pending, delivery recording and Buyer release are paused.")
        s.btn("Send proposal")
        s.btn("Cancel", "secondary")

    P.append(mobile(sc("SC-21"), sc("SC-21") + " (U7)", refund, ["No partial amounts and no other destination.", "Only the proposer can withdraw, until the counterparty accepts."]))

    def respond(s):
        s.bar("Refund proposal", left="‹ Back")
        s.kv([("Proposed by", "Seller (seller01)"), ("Reason", "Item out of stock"), ("Amount", VND), ("Refund to", "Original funding source")])
        s.banner("info", "Accepting starts the refund and closes release and dispute choices.")
        s.btn("Accept refund")
        s.btn("Reject", "secondary")

    P.append(mobile(sc("SC-22"), sc("SC-22") + " (U8)", respond, ["The proposer never sees Accept on their own proposal.", "Reject restores delivery and release; saved delivery stays."]))

    def odispute(s):
        s.bar("Open dispute", left="‹ Back")
        s.field("Reason", "", tall=True)
        s.field("Initial evidence (optional)", "")
        s.banner("warn", "Opening a dispute pauses release and refund, cancels any pending refund proposal and allows one dispute per escrow.")
        s.btn("Open dispute")

    P.append(mobile(sc("SC-23"), sc("SC-23") + " (U5)", odispute, ["Not available while funding is pending, after a payout is reserved, or if a dispute exists."]))

    def room(s):
        s.bar("Dispute room", left="‹ Escrow")
        s.banner("warn", "Dispute OPEN. Release, refund and delivery are paused until an Admin decides.")
        s.kv([("Opened by", "Buyer"), ("Reason", "Item not as described")])
        s.h("Evidence")
        s.card("Buyer · r1", "2026-11-28 09:12 · Photos of the item", "r1")
        s.card("Seller · r2", "2026-11-28 14:40 · Original listing", "r2")
        s.btn("Add evidence")
        s.banner("info", "Variant RESOLVED: Admin decided a full refund. Evidence is closed; payment pending.")

    P.append(mobile(sc("SC-24"), sc("SC-24") + " (U5, U6)", room, ["Evidence is append-only and attributed; neither party can overwrite the other's."]))

    def evid(s):
        s.bar("Add evidence", left="‹ Dispute")
        s.field("Explanation", "", tall=True)
        s.field("Attachment (name or note)", "")
        s.banner("info", "Saved with your name and time. Both parties and the Admin can see it.")
        s.btn("Submit evidence")
        s.banner("warn", "Variant: evidence window closed. An Admin decision was already saved.")

    P.append(mobile(sc("SC-25"), sc("SC-25") + " (U6)", evid, ["Repeating the same operation returns the existing receipt."]))
    return P


# ---------------------------------------------------------------- admin
def admin_pages():
    P = []

    def shell(s, active):
        s.bar("EPS Admin", right="Admin · Logout")
        return desktop_sidebar(s, ["Dashboard", "Disputes", "Policy", "Audit", "Reconciliation"], active)

    def wide(name, title, active, main, notes, mobile_build=None):
        p = WPage(name, title)
        s = Screen(p, 40, D, label=DESK)
        side = shell(s, active)
        s.cols([.17, .83], side, main)
        s.end()
        y = s.y + 30
        if mobile_build:
            m = Screen(p, 40, M, top=y, label=MOB + " (cards replace the table)")
            mobile_build(m)
            m.end()
            p.notes(440, notes, y=y, w=520)
        else:
            p.notes(40, notes, y=y, w=520)
        return p

    def dash(c):
        c.chips(["Last 30 days", "All types", "Refresh"], 0)

        def t1(a): a.stat("Open disputes", "3")
        def t2(a): a.stat("Unresolved attempts", "2")
        def t3(a): a.stat("VND held", "120,000,000")
        c.cols([.33, .33, .34], t1, t2, t3)

        def t4(a): a.stat("VND released", "80,000,000")
        def t5(a): a.stat("VND refunded", "15,000,000")
        def t6(a): a.stat("Escrows", "42")
        c.cols([.33, .33, .34], t4, t5, t6)
        c.table(["State", "Count", "VND"], [["HELD", "9", "120,000,000"], ["RELEASE_PENDING", "1", "10,000,000"], ["FUNDING_PENDING", "1", "not counted as held"]], [.4, .2, .4])
        c.banner("neutral", "Simulated data · refreshed 2026-12-01 10:42. Pending payouts count once within held; unconfirmed funding is not held.")

    P.append(wide(sc("SC-30"), sc("SC-30") + " (A3)", 0, dash, ["Read-only; invalid filters are rejected rather than substituted.", "Unresolved items link to SC-35.", "A failed refresh shows the earlier view clearly marked with its refresh time."]))

    def dq_main(c):
        c.table(["Escrow", "Opened", "Evidence", "Amount (VND)", "Status"], [["E-1042", "2026-11-28", "2 items", "25,000,000", "OPEN"], ["E-1033", "2026-11-26", "4 items", "8,000,000", "OPEN"]], [.16, .2, .18, .26, .2])

    def dq_m(m):
        m.bar("Disputes", right="Menu")
        m.card("E-1042 · 25,000,000 VND", "Opened 2026-11-28 · 2 evidence items", "OPEN")
        m.card("E-1033 · 8,000,000 VND", "Opened 2026-11-26 · 4 evidence items", "OPEN")

    P.append(wide(sc("SC-31"), sc("SC-31") + " (A1)", 1, dq_main, ["Rows become cards on small screens."], dq_m))

    def review(c):
        def left(a):
            a.h("Agreement")
            a.kv([("Escrow", "E-1042"), ("Amount", VND), ("Criteria", "Works, matches listing")])
            a.h("Evidence (latest revision r3)")
            a.card("Buyer · r1", "Photos of the item", "r1")
            a.card("Seller · r2", "Original listing", "r2")

        def right(a):
            a.h("Decision")
            a.radio("Outcome", ["Release to Seller", "Refund to Original Funding Source"], 1)
            a.field("Rationale (required)", "", tall=True)
            a.banner("warn", "Final: one decision, no appeal. Evidence closes when saved.")
            a.btn("Save decision and start payout")
            a.banner("info", "Variant: new evidence arrived. Review the update before deciding.")

        c.cols([.55, .45], left, right)

    P.append(wide(sc("SC-32"), sc("SC-32") + " (A1)", 1, review, ["Payment shows pending after saving; RELEASED or REFUNDED only after provider confirmation.", "Competing decisions: the first valid one wins; an opposite decision cannot replace it."]))

    def policy(c):
        c.kv([("Current version", "v3 · updated 2026-11-20 by admin1")])
        c.check("GOODS: evidence required", False)
        c.check("SERVICES: evidence required", True)
        c.field("Reason for change", "")
        c.banner("info", "Applies to escrows created after saving. Existing escrows keep their snapshot.")
        c.btn("Save new version")

    P.append(wide(sc("SC-33"), sc("SC-33") + " (A2)", 2, policy, ["Only the evidence-required flags are editable.", "If another Admin saved first, the newer version is shown for fresh review."]))

    def audit(c):
        c.chips(["Escrow E-1042", "Last 7 days", "All events"], 0)
        c.table(["Time", "Actor", "Action", "Reference", "Before → after", "Result"],
                [["10:14", "buyer01", "Fund", "FA-77", "AWAITING_FUNDING → FUNDING_PENDING", "Accepted"], ["10:15", "Bank mock", "Result", "FA-77", "attempt UNKNOWN", "Pending"]],
                [.1, .14, .12, .12, .4, .12])
        c.banner("neutral", "Read-only. Sensitive fields are masked; no edit or delete.")

    P.append(wide(sc("SC-34"), sc("SC-34") + " (A4)", 3, audit, ["An empty result is shown as empty, never as payment success."]))

    def rq_main(c):
        c.table(["Attempt", "Escrow", "Operation", "Provider", "Status", "Next"],
                [["FA-77", "E-1060", "Funding", "Bank mock", "UNKNOWN", "Query"], ["RA-11", "E-1042", "Release", "Bank mock", "FAILED", "Retry"]],
                [.12, .14, .16, .18, .18, .22])

    def rq_m(m):
        m.bar("Reconciliation", right="Menu")
        m.card("FA-77 · Funding · Bank mock", "Escrow E-1060 · Next: Query", "UNKNOWN")
        m.card("RA-11 · Release · Bank mock", "Escrow E-1042 · Next: Retry", "FAILED")

    P.append(wide(sc("SC-35"), sc("SC-35") + " (A5)", 4, rq_main, ["Lists unresolved and confirmed-failed attempts only."], rq_m))

    def att(c):
        c.kv([("Attempt", "RA-11 · Release · Bank mock"), ("Escrow", "E-1042 · RELEASE_PENDING"), ("Approved direction", "Release to Seller, " + VND), ("Last provider response", "FAILED, no money moved")])
        c.btn("Query provider (original reference)")
        c.btn("Retry in the same direction", "primary")
        c.btn("Retry (disabled while unknown or pending)", "disabled")
        c.banner("warn", "Admin cannot mark money as successful or fund on the Buyer's behalf.")

    P.append(wide(sc("SC-36"), sc("SC-36") + " (A5)", 4, att, ["Retry appears only after authoritative failure with no money moved; the two retry buttons show its enabled and disabled states.", "Funding failures return to AWAITING_FUNDING; only the Buyer funds again."]))
    return P
