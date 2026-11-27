"""Execute the quickstart validation scenarios (specs/001-eps-mvp-escrow/quickstart.md §6)
against a RUNNING stack (native or Docker) over HTTP, and write a results table.

    # V1–V18 (needs the stack up: API :8000, simulated providers :8100)
    python scripts/run_quickstart.py all --out results.md
    # V19 needs the simulated providers stopped in the middle:
    python scripts/run_quickstart.py v19-setup     # providers UP
    python scripts/run_quickstart.py v19-decide    # providers DOWN
    python scripts/run_quickstart.py v19-finish --out results.md   # providers UP again

Privileged identities are seeded with the operator CLI (``--cli``), exactly as in quickstart §3.
Everything else goes through the public API and the Simulator's control API — the same calls
the web UI and the Simulator console make. Demo/verification tool; requires httpx + psycopg.
"""

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from totp import code as totp_code  # noqa: E402

PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << >>\n%%EOF\n"
PASSWORD = "Correct-Horse-9"  # noqa: S105 - demo accounts created by this run
STATE = Path(__file__).resolve().parent / ".quickstart-state.json"


class Fail(AssertionError):
    pass


def check(condition, message: str):
    if not condition:
        raise Fail(message)


# ----------------------------------------------------------------------------- clients

@dataclass
class Person:
    http: httpx.Client
    login: str
    secret: str = ""
    csrf: str = ""

    def get(self, path, **kw):
        return self.http.get(path, **kw)

    def post(self, path, **kw):
        headers = {"X-CSRF-Token": self.csrf, "Idempotency-Key": f"qs-{uuid.uuid4()}",
                   **kw.pop("headers", {})}
        return self.http.post(path, headers=headers, **kw)

    def escrow(self, eid):
        r = self.get(f"/escrows/{eid}")
        check(r.status_code == 200, f"GET escrow {r.status_code} {r.text}")
        return r.json()


@dataclass
class Ctx:
    api: str
    mock: str
    cli: list[str]
    cli_cwd: str
    db_url: str
    run: str = field(default_factory=lambda: uuid.uuid4().hex[:6])
    people: dict = field(default_factory=dict)

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=self.api, timeout=30)

    def control(self) -> httpx.Client:
        return httpx.Client(base_url=self.mock, timeout=30)

    # -- identities
    def register(self, role: str) -> Person:
        login = f"qs-{self.run}-{role}@demo.local"
        c = self.client()
        r = c.post("/auth/register", json={"login_identifier": login, "display_name": role.title(),
                                           "password": PASSWORD})
        check(r.status_code == 201, f"register {r.text}")
        e = r.json()
        secret = e["otpauth_uri"].split("secret=")[1].split("&")[0]
        r = c.post("/auth/register/verify-mfa", json={"enrollment_token": e["enrollment_token"],
                                                      "code": totp_code(secret, _step())})
        check(r.json().get("status") == "ACTIVE", f"activation {r.text}")
        p = Person(c, login, secret)
        self.sign_in(p, next_step=True)
        return p

    def sign_in(self, p: Person, next_step=False):
        r = p.http.post("/auth/login", json={"login_identifier": p.login, "password": PASSWORD})
        check(r.status_code == 200, f"login {r.text}")
        code = totp_code(p.secret, _step() + (1 if next_step else 0))
        r = p.http.post("/auth/login/mfa", json={"challenge_token": r.json()["challenge_token"],
                                                 "code": code})
        check(r.status_code == 200, f"login mfa {r.text}")
        p.csrf = p.http.cookies["eps_csrf"]

    def cli_run(self, *args) -> dict:
        out = subprocess.run([*self.cli, *args], cwd=self.cli_cwd, capture_output=True,  # noqa: S603
                             text=True, check=True).stdout
        return dict(re.findall(r"^\s+(\w+): (.+)$", out, re.M))

    def admin(self) -> Person:
        if "admin" not in self.people:
            out = self.cli_run("seed-admin", "--login",
                               f"qs-admin-{self.run}-{uuid.uuid4().hex[:4]}@eps.local",
                               "--name", "Quickstart Admin")
            c = self.client()
            r = c.post("/auth/login", json={"login_identifier": out["login"],
                                            "password": out["password"]})
            check(r.status_code == 200, f"admin login {r.text}")
            r = c.post("/auth/login/mfa", json={"challenge_token": r.json()["challenge_token"],
                                                "code": totp_code(out["totp_secret"], _step())})
            check(r.status_code == 200, f"admin mfa {r.text}")
            self.people["admin"] = Person(c, out["login"], out["totp_secret"],
                                          c.cookies["eps_csrf"])
            self.people["admin_secrets"] = [out["password"], out["totp_secret"]]
        return self.people["admin"]

    def _person(self, role: str) -> Person:
        if role not in self.people:  # register lazily, exactly once per run
            self.people[role] = self.register(role)
        return self.people[role]

    def buyer(self) -> Person:
        return self._person("buyer")

    def seller(self) -> Person:
        return self._person("seller")


def _step() -> int:
    return int(time.time()) // 30


# ----------------------------------------------------------------------------- building blocks

def provider(ctx: Ctx, reference: str, action: str) -> dict:
    with ctx.control() as m:
        ins = next(i for i in m.get("/control/instructions").json()
                   if i["eps_reference"] == reference)
        r = m.post(f"/control/instructions/{ins['id']}/{action}")
        check(r.status_code == 200, f"simulator {action}: {r.text}")
        return r.json()


def set_mode(ctx: Ctx, name: str, mode: str):
    with ctx.control() as m:
        m.put(f"/control/providers/{name}/dispatch-mode", json={"mode": mode})


def ref(escrow: dict) -> str:
    return escrow["payment_status"]["current_attempt"]["reference"]


def create(ctx: Ctx, kind="GOODS", amount=1_500_000) -> str:
    r = ctx.buyer().post("/escrows", json={
        "seller_login_identifier": ctx.seller().login, "transaction_type": kind,
        "amount_vnd": amount, "deliverable_description": "10 handmade ceramic cups",
        "acceptance_criteria": "All cups intact and matching the photos"})
    check(r.status_code == 201, f"create {r.text}")
    return r.json()["id"]


def accept(ctx: Ctx, eid: str):
    r = ctx.seller().post(f"/escrows/{eid}/seller-response", json={"decision": "ACCEPT"})
    check(r.json().get("state") == "AWAITING_FUNDING", f"accept {r.text}")


def fund(ctx: Ctx, eid: str, via="BANK") -> dict:
    r = ctx.buyer().post(f"/escrows/{eid}/funding", json={"provider": via, "terms_confirmed": True})
    check(r.status_code == 202, f"fund {r.text}")
    return r.json()


def held(ctx: Ctx, kind="GOODS", via="BANK") -> str:
    eid = create(ctx, kind)
    accept(ctx, eid)
    provider(ctx, ref(fund(ctx, eid, via)), "succeed")
    check(ctx.buyer().escrow(eid)["state"] == "HELD", "not HELD after funding success")
    return eid


def delivered(ctx: Ctx) -> str:
    eid = held(ctx)
    r = ctx.seller().post(f"/escrows/{eid}/delivery", data={"explanation": "Delivered"})
    check(r.json().get("state") == "DELIVERED", f"delivery {r.text}")
    return eid


def attempt_id(ctx: Ctx, reference: str) -> str:
    for status in ("", "SUCCEEDED"):
        r = ctx.admin().get("/admin/payment-attempts", params={"status": status} if status else {})
        for a in r.json():
            if a["reference"] == reference:
                return a["id"]
    raise Fail(f"attempt {reference} not in Admin worklist")


def open_dispute(ctx: Ctx, eid: str) -> str:
    r = ctx.buyer().post(f"/escrows/{eid}/dispute",
                         data={"reason": "Never arrived", "explanation": "Tracking shows nothing"})
    check(r.status_code == 201, f"dispute {r.text}")
    return r.json()["id"]


# ----------------------------------------------------------------------------- scenarios

def v1(ctx):
    seller_account = ctx.seller().get("/auth/me").json()["payout_destination"]
    eid = create(ctx)
    states = [ctx.buyer().escrow(eid)["state"]]
    accept(ctx, eid)
    states.append(ctx.buyer().escrow(eid)["state"])
    r = fund(ctx, eid)
    states.append(r["state"])
    provider(ctx, ref(r), "succeed")
    states.append(ctx.buyer().escrow(eid)["state"])
    states.append(ctx.seller().post(f"/escrows/{eid}/delivery",
                                    data={"explanation": "Handed over"}).json()["state"])
    r = ctx.buyer().post(f"/escrows/{eid}/release").json()
    states.append(r["state"])
    with ctx.control() as m:
        ins = next(i for i in m.get("/control/instructions").json() if i["eps_reference"] == ref(r))
    check(ins["counterparty_ref"] == seller_account, "release not to the Seller destination")
    provider(ctx, ref(r), "succeed")
    states.append(ctx.buyer().escrow(eid)["state"])
    check(states == ["AWAITING_SELLER", "AWAITING_FUNDING", "FUNDING_PENDING", "HELD", "DELIVERED",
                     "RELEASE_PENDING", "RELEASED"], f"states {states}")
    ctx.people["v1_escrow"] = eid
    return f"{' → '.join(states)}; release sent to {seller_account}"


def v2(ctx):
    eid = held(ctx, "SERVICES")
    r = ctx.seller().post(f"/escrows/{eid}/delivery", data={"explanation": "Done"})
    check(r.status_code == 422 and r.json()["code"] == "EVIDENCE_REQUIRED", r.text)
    r = ctx.seller().post(f"/escrows/{eid}/delivery", data={"explanation": "Done"},
                          files=[("files", ("report.pdf", PDF, "application/pdf"))])
    check(r.json().get("state") == "DELIVERED", r.text)
    return "no file → 422 EVIDENCE_REQUIRED; with PDF → DELIVERED"


def v3_v4_v5(ctx):
    eid = create(ctx)
    accept(ctx, eid)
    set_mode(ctx, "bank", "TIMEOUT")
    try:
        fund(ctx, eid)
    finally:
        set_mode(ctx, "bank", "NORMAL")
    e = ctx.buyer().escrow(eid)
    attempt = e["payment_status"]["current_attempt"]
    check(e["state"] == "FUNDING_PENDING" and attempt["status"] == "UNKNOWN", f"V3 {e['state']}")
    check(not {"CANCEL", "FUND"} & set(e["allowed_actions"]), "V3 cancel/fund offered")
    c = ctx.buyer().post(f"/escrows/{eid}/cancel", json={"reason": "x"})
    check(c.status_code == 409, f"V3 cancel {c.status_code}")
    v3 = ("attempt UNKNOWN, FUNDING_PENDING, no CANCEL/FUND actions, "
          f"cancel → 409 {c.json()['code']}")

    held_ = provider(ctx, ref(e), "succeed?hold=true")
    check(held_["held"] is True and ctx.buyer().escrow(eid)["state"] == "FUNDING_PENDING",
          "V4 hold")
    out = provider(ctx, ref(e), "deliver-held")["callback"]["response"]["outcome"]
    check(out == "APPLIED" and ctx.buyer().escrow(eid)["state"] == "HELD", f"V4 {out}")
    v4 = "held callback delivered → APPLIED, HELD once"

    outs = [provider(ctx, ref(e), a)["callback"]["response"]["outcome"]
            for a in ("resend", "resend-new-id")]
    check(outs == ["DUPLICATE", "DUPLICATE"], f"V5 {outs}")
    reference = ctx.buyer().escrow(eid)["reference"]
    events = ctx.admin().get("/admin/audit-events", params={
        "escrow_reference": reference, "event_type": "PROVIDER_MESSAGE_RECEIVED"}).json()["items"]
    outcomes = [ev["details"].get("outcome") for ev in events]
    check(outcomes.count("DUPLICATE") >= 2 and outcomes.count("APPLIED") == 1, f"V5 {outcomes}")
    attempts = [a for a in ctx.admin().get("/admin/payment-attempts",
                                           params={"status": "SUCCEEDED"}).json()
                if a["escrow_reference"] == reference]
    check(len(attempts) == 1, "V5 double credit")
    v5 = f"resend / resend-new-id → DUPLICATE ×2; audit outcomes {outcomes}; one SUCCEEDED attempt"
    return v3, v4, v5


def v6_v7(ctx):
    eid = create(ctx)
    accept(ctx, eid)
    provider(ctx, ref(fund(ctx, eid, "BANK")), "fail")
    e = ctx.buyer().escrow(eid)
    check(e["state"] == "AWAITING_FUNDING" and "FUND" in e["allowed_actions"], f"V6 {e['state']}")
    provider(ctx, ref(fund(ctx, eid, "GATEWAY")), "succeed")
    e = ctx.buyer().escrow(eid)
    check((e["state"], e["funding_provider"]) == ("HELD", "GATEWAY"), "V6 refund via gateway")
    v6 = "Bank FAILED → AWAITING_FUNDING (FUND offered) → Gateway → HELD"

    pid = ctx.seller().post(f"/escrows/{eid}/refund-proposals",
                            json={"reason": "Out of stock"}).json()["id"]
    r = ctx.buyer().post(f"/escrows/{eid}/refund-proposals/{pid}/response",
                         json={"decision": "ACCEPT"}).json()
    check(r["state"] == "REFUND_PENDING", f"V7 {r['state']}")
    with ctx.control() as m:
        ins = next(i for i in m.get("/control/instructions").json() if i["eps_reference"] == ref(r))
    check(ins["provider"] == "GATEWAY" and ins["counterparty_ref"].startswith("SIM-GW-TOK-"),
          f"V7 instruction {ins}")
    provider(ctx, ref(r), "succeed")
    check(ctx.buyer().escrow(eid)["state"] == "REFUNDED", "V7 not REFUNDED")
    return v6, f"REFUND_PENDING → REFUNDED; refund sent to GATEWAY {ins['counterparty_ref']}"


def v8_v9_v10_v11(ctx):
    eid = held(ctx)
    pid = ctx.buyer().post(f"/escrows/{eid}/refund-proposals",
                           json={"reason": "Changed"}).json()["id"]
    r = ctx.buyer().post(f"/escrows/{eid}/refund-proposals/{pid}/response",
                         json={"decision": "ACCEPT"})
    check(r.status_code == 403 and r.json()["code"] == "SELF_APPROVAL", f"V8 {r.text}")
    v8 = "proposer accepting own proposal → 403 SELF_APPROVAL"

    did = open_dispute(ctx, eid)
    e = ctx.seller().escrow(eid)
    check(e["refund_proposal"]["status"] == "INVALIDATED", "V9 proposal not invalidated")
    check(e["allowed_actions"] == ["SUBMIT_EVIDENCE"], f"V9 actions {e['allowed_actions']}")
    v9 = "proposal INVALIDATED; only SUBMIT_EVIDENCE remains"

    admin = ctx.admin()
    n = admin.get(f"/admin/disputes/{did}").json()["dispute"]["evidence_revision"]
    ctx.seller().post(f"/disputes/{did}/evidence", data={"explanation": "Signed receipt"},
                      files=[("files", ("receipt.pdf", PDF, "application/pdf"))])
    r = admin.post(f"/admin/disputes/{did}/decision",
                   json={"outcome": "RELEASE", "reason": "Receipt", "reviewed_revision": n})
    check(r.status_code == 409 and r.json()["code"] == "STALE_EVIDENCE_REVISION", f"V10 {r.text}")
    r = admin.post(f"/admin/disputes/{did}/decision",
                   json={"outcome": "RELEASE", "reason": "Signed receipt is convincing",
                         "reviewed_revision": n + 1})
    check(r.status_code == 202 and r.json()["state"] == "RELEASE_PENDING", f"V10 {r.text}")
    v10 = f"decision on revision {n} → 409 STALE_EVIDENCE_REVISION; on {n + 1} → 202"

    first = ref(r.json())
    provider(ctx, first, "fail")
    check(ctx.buyer().escrow(eid)["state"] == "RELEASE_PENDING", "V11 direction not locked")
    r = admin.post(f"/admin/payment-attempts/{attempt_id(ctx, first)}/retry",
                   json={"reason": "Bank reported a technical failure"})
    check(r.status_code == 202 and r.json()["retry_of"], f"V11 retry {r.text}")
    provider(ctx, r.json()["reference"], "succeed")
    check(ctx.buyer().escrow(eid)["state"] == "RELEASED", "V11 not RELEASED")
    return v8, v9, v10, "first payout FAILED (stays RELEASE_PENDING) → linked retry → RELEASED"


def v12(ctx):
    eid = delivered(ctx)
    set_mode(ctx, "bank", "TIMEOUT")
    try:
        r = ctx.buyer().post(f"/escrows/{eid}/release").json()
    finally:
        set_mode(ctx, "bank", "NORMAL")
    e = ctx.buyer().escrow(eid)
    check(e["payment_status"]["current_attempt"]["status"] == "UNKNOWN", "V12 not UNKNOWN")
    provider(ctx, ref(r), "succeed?hold=true")
    q = ctx.admin().post(f"/admin/payment-attempts/{attempt_id(ctx, ref(r))}/status-query").json()
    check((q["outcome"], q["escrow_state"]) == ("APPLIED", "RELEASED"), f"V12 {q}")
    late = provider(ctx, ref(r), "deliver-held")["callback"]["response"]["outcome"]
    check(late == "DUPLICATE", f"V12 late callback {late}")
    return "UNKNOWN → status query APPLIED → RELEASED; late callback DUPLICATE"


def v13(ctx):
    spec = httpx.get(ctx.api + "/openapi.json").json()
    bad = [f"{m.upper()} {p}" for p, ms in spec["paths"].items() for m in ms
           if re.search(r"succeed|success|mark|force|override|set-state|direction", p, re.I)]
    check(bad == [], f"V13 {bad}")
    return f"{len(spec['paths'])} API paths inspected: none sets SUCCEEDED/HELD/RELEASED/REFUNDED"


def v14(ctx):
    own = ctx.cli_run("seed-merchant", "--name", "QS Marketplace", "--seller-login",
                      ctx.seller().login)
    other = ctx.cli_run("seed-merchant", "--name", "QS Other", "--seller-login", ctx.buyer().login)
    auth = (own["client_id"], own["client_secret"])
    ctx.people["merchant_secret"] = own["client_secret"]
    with httpx.Client(base_url=ctx.api, timeout=30) as m:
        r = m.post("/merchant/escrows", auth=auth, headers={"Idempotency-Key": f"qs-{ctx.run}-m1"},
                   json={"buyer_login_identifier": ctx.buyer().login, "transaction_type": "GOODS",
                         "amount_vnd": 2_500_000, "deliverable_description": "1 handmade lamp",
                         "acceptance_criteria": "Works"})
        check(r.status_code == 201, f"V14 create {r.text}")
        reference = r.json()["reference"]
        got = m.get(f"/merchant/escrows/{reference}", auth=auth)
        check(got.status_code == 200 and set(got.json()) == {
            "reference", "state", "transaction_type", "amount_vnd", "pending_query_reference",
            "created_at", "updated_at", "simulated"}, f"V14 get {got.text}")
        cross = m.get(f"/merchant/escrows/{reference}",
                      auth=(other["client_id"], other["client_secret"])).status_code
        human = ctx.buyer().escrow(ctx.people["v1_escrow"])["reference"]
        human_status = m.get(f"/merchant/escrows/{human}", auth=auth).status_code
        login = m.post("/auth/login", json={"login_identifier": own["client_id"],
                                            "password": own["client_secret"]}).status_code
    check((cross, human_status, login) == (404, 404, 401), f"V14 {(cross, human_status, login)}")
    return "201; 200 with 8 minimal fields; other client 404; human-created 404; human login 401"


def v15(ctx):
    old = create(ctx, amount=1_000_000)
    admin = ctx.admin()
    current = admin.get("/admin/policy").json()
    r = admin.post("/admin/policy/versions", json={
        "base_version": current["version"], "goods_evidence_required": True,
        "services_evidence_required": current["services_evidence_required"],
        "change_reason": "Quickstart V15: require photos for goods"})
    check(r.status_code == 201, f"V15 publish {r.text}")
    new_version = r.json()["version"]
    new = create(ctx, amount=1_100_000)
    try:
        snap_old = ctx.buyer().escrow(old)["policy_snapshot"]
        snap_new = ctx.buyer().escrow(new)["policy_snapshot"]
        check(snap_old["evidence_required"] is False and snap_new["evidence_required"] is True,
              f"V15 snapshots {snap_old} {snap_new}")
        for eid in (old, new):
            accept(ctx, eid)
            provider(ctx, ref(fund(ctx, eid)), "succeed")
        old_d = ctx.seller().post(f"/escrows/{old}/delivery", data={"explanation": "text only"})
        new_d = ctx.seller().post(f"/escrows/{new}/delivery", data={"explanation": "text only"})
        check(old_d.json().get("state") == "DELIVERED", f"V15 old {old_d.text}")
        check(new_d.status_code == 422, f"V15 new {new_d.text}")
    finally:  # restore the original flags (as a further version) for later demos
        admin.post("/admin/policy/versions", json={
            "base_version": new_version, "goods_evidence_required": current[
                "goods_evidence_required"], "services_evidence_required": current[
                "services_evidence_required"], "change_reason": "Quickstart V15: restore"})
    return (f"old escrow snapshot v{snap_old['version']} (text-only delivery accepted); new "
            f"v{snap_new['version']} (text-only → 422); policy restored afterwards")


def v16(ctx):
    import psycopg

    reference = ctx.buyer().escrow(ctx.people["v1_escrow"])["reference"]
    r = ctx.admin().get("/admin/audit-events", params={"escrow_reference": reference})
    items = r.json()["items"]
    ids = [i["id"] for i in items]
    check(items and ids == sorted(ids), "V16 order")
    secrets = [PASSWORD, ctx.buyer().secret, ctx.seller().secret,
               *ctx.people.get("admin_secrets", []), ctx.people.get("merchant_secret", "x" * 40)]
    full = ctx.admin().get("/admin/audit-events", params={"limit": 200}).text
    check(not [s for s in secrets if s and s in full], "V16 secret found in audit output")
    with psycopg.connect(ctx.db_url) as conn:
        try:
            conn.execute("UPDATE audit_logs SET reason = 'tampered' WHERE id = %s", (ids[0],))
            raise Fail("V16 UPDATE succeeded")
        except psycopg.Error as exc:
            err = str(exc).splitlines()[0]
    return f"{len(items)} ordered events, no secrets; UPDATE rejected: {err}"


def v17(ctx):
    p = ctx.register("locked")
    statuses = []
    for _ in range(5):
        statuses.append(p.http.post("/auth/login", json={"login_identifier": p.login,
                                                         "password": "Wrong-pass-1"}).status_code)
    r = p.http.post("/auth/login", json={"login_identifier": p.login, "password": PASSWORD})
    check(r.status_code == 423 and r.json()["code"] == "ACCOUNT_LOCKED", f"V17 {r.text}")
    return f"5 wrong passwords {statuses} → correct password now 423 ACCOUNT_LOCKED"


def v18(ctx, wait_s: int):
    eid = delivered(ctx)
    r = ctx.buyer().post(f"/escrows/{eid}/release").json()  # Simulator left untouched
    reference, aid = ref(r), None
    deadline = time.time() + wait_s
    status = None
    while time.time() < deadline:
        status = ctx.buyer().escrow(eid)["payment_status"]["current_attempt"]["status"]
        if status == "UNKNOWN":
            break
        time.sleep(5)
    check(status == "UNKNOWN", f"V18 still {status} after {wait_s}s (is the sweeper enabled?)")
    e = ctx.buyer().escrow(eid)
    events = ctx.admin().get("/admin/audit-events", params={
        "escrow_reference": e["reference"], "event_type": "ATTEMPT_UNKNOWN"}).json()["items"]
    check(events and events[-1]["actor_type"] == "SYSTEM", "V18 audit")
    check(e["state"] == "RELEASE_PENDING", "V18 state")
    aid = attempt_id(ctx, reference)
    return ("PENDING → UNKNOWN by sweeper (audit ATTEMPT_UNKNOWN, SYSTEM); "
            f"RELEASE_PENDING [{aid[:8]}]")


# ----------------------------------------------------------------------------- V19 (3 phases)

def v19_setup(ctx):
    eid = delivered(ctx)
    did = open_dispute(ctx, eid)
    ctx.people["v19"] = {"escrow": eid, "dispute": did}
    return "dispute open on a delivered escrow"


def v19_decide(ctx):
    with ctx.control() as m:
        try:
            m.get("/health")
            raise Fail("simulated providers are still running — stop them first")
        except httpx.HTTPError:
            pass
    s = ctx.people["v19"]
    r = ctx.admin().post(f"/admin/disputes/{s['dispute']}/decision",
                         json={"outcome": "RELEASE", "reason": "Delivered", "reviewed_revision": 1})
    check(r.status_code == 202, f"V19 decision {r.text}")
    e = ctx.buyer().escrow(s["escrow"])
    att = e["payment_status"]["current_attempt"]
    check(att["status"] == "UNKNOWN", f"V19 expected UNKNOWN, got {att['status']}")
    s.update(reference=att["reference"], attempt=att["id"], amount=att["amount_vnd"])
    return "decision RELEASE while providers down → attempt UNKNOWN"


def v19_finish(ctx, grace_wait: int):
    s = ctx.people["v19"]
    time.sleep(grace_wait)  # dispatch timeout + NOT_FOUND grace must elapse (FR-032)
    q = ctx.admin().post(f"/admin/payment-attempts/{s['attempt']}/status-query").json()
    check((q["provider_reported_status"], q["attempt"]["status"]) == ("NOT_FOUND", "FAILED"),
          f"V19 query {q}")
    r = ctx.admin().post(f"/admin/payment-attempts/{s['attempt']}/retry",
                         json={"reason": "Bank never received the instruction"})
    check(r.status_code == 202, f"V19 retry {r.text}")
    provider(ctx, r.json()["reference"], "succeed")
    check(ctx.buyer().escrow(s["escrow"])["state"] == "RELEASED", "V19 not RELEASED")
    replay = httpx.post(f"{ctx.mock}/bank/instructions", json={
        "eps_reference": s["reference"], "kind": "RELEASE", "amount_vnd": s["amount"],
        "currency": "VND", "counterparty_ref": None,
        "callback_url": f"{ctx.api}/provider-callbacks/bank"})
    check(replay.status_code == 409 and replay.json()["code"] == "REFERENCE_VOIDED",
          f"V19 replay {replay.status_code} {replay.text}")
    payouts = [a for a in ctx.admin().get("/admin/payment-attempts",
                                          params={"status": "SUCCEEDED"}).json()
               if a["kind"] == "RELEASE"
               and a["escrow_reference"] == q["attempt"]["escrow_reference"]]
    check(len(payouts) == 1, "V19 more than one successful payout")
    return ("status query NOT_FOUND → FAILED; one retry → RELEASED; replayed original → "
            "409 REFERENCE_VOIDED; exactly one successful payout")


# ----------------------------------------------------------------------------- runner

TITLES = {
    "V1": "Happy path → RELEASED", "V2": "Services require evidence", "V3": "Timeout ≠ failure",
    "V4": "Late callback", "V5": "Duplicate callback", "V6": "Confirmed funding failure",
    "V7": "Mutual refund via original source", "V8": "Self-approval blocked",
    "V9": "Dispute invalidates proposal", "V10": "Stale evidence revision",
    "V11": "Failed payout + retry", "V12": "Unknown payout → query", "V13": "No manual success",
    "V14": "Merchant isolation", "V15": "Policy snapshot", "V16": "Audit immutability & secrets",
    "V17": "Lockout", "V18": "Never-answered instruction",
    "V19": "Lost instruction → voided reference → one retry",
}


def run_all(ctx: Ctx, wait_s: int) -> dict[str, tuple[bool, str]]:
    results: dict[str, tuple[bool, str]] = {}
    steps = [
        (("V1",), lambda: (v1(ctx),)), (("V2",), lambda: (v2(ctx),)),
        (("V3", "V4", "V5"), lambda: v3_v4_v5(ctx)), (("V6", "V7"), lambda: v6_v7(ctx)),
        (("V8", "V9", "V10", "V11"), lambda: v8_v9_v10_v11(ctx)), (("V12",), lambda: (v12(ctx),)),
        (("V13",), lambda: (v13(ctx),)), (("V14",), lambda: (v14(ctx),)),
        (("V15",), lambda: (v15(ctx),)), (("V16",), lambda: (v16(ctx),)),
        (("V17",), lambda: (v17(ctx),)), (("V18",), lambda: (v18(ctx, wait_s),)),
    ]
    for ids, fn in steps:
        try:
            for vid, note in zip(ids, fn(), strict=True):
                results[vid] = (True, note)
        except Exception as exc:  # record and continue with the next scenario
            for vid in ids:
                results.setdefault(vid, (False, f"{type(exc).__name__}: {exc}"))
        for vid in ids:
            print(f"{vid}: {'PASS' if results[vid][0] else 'FAIL'} — {results[vid][1]}")
    return results


def write(out: Path, results: dict[str, tuple[bool, str]], header: str):
    lines = [header, "", "| # | Scenario | Result | Evidence |", "|---|---|---|---|"]
    for vid in sorted(results, key=lambda v: int(v[1:])):
        ok, note = results[vid]
        lines.append(f"| {vid} | {TITLES[vid]} | {'PASS' if ok else 'FAIL'} | "
                     f"{note.replace('|', '/')} |")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("phase", choices=["all", "v19-setup", "v19-decide", "v19-finish"])
    ap.add_argument("--api", default="http://localhost:8000/api/v1")
    ap.add_argument("--mock", default="http://localhost:8100")
    ap.add_argument("--cli", default=None,
                    help='operator CLI (default: this Python with -m app.cli), e.g. '
                         '"docker compose exec -T backend python -m app.cli"')
    ap.add_argument("--cli-cwd", default=str(Path(__file__).resolve().parents[1] / "backend"))
    ap.add_argument("--db-url", default=os.environ.get(
        "EPS_DB_URL", "postgresql://eps:eps@localhost:5432/eps"))
    ap.add_argument("--wait", type=int, default=200, help="V18 max seconds to wait")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    cli = shlex.split(a.cli) if a.cli else [sys.executable, "-m", "app.cli"]
    ctx = Ctx(a.api, a.mock, cli, a.cli_cwd, a.db_url)

    if a.phase == "all":
        results = run_all(ctx, a.wait)
        if a.out:
            write(a.out, results, f"Run `{ctx.run}`")
        return 0 if all(ok for ok, _ in results.values()) else 1

    if a.phase != "v19-setup":
        saved = json.loads(STATE.read_text(encoding="utf-8"))
        ctx.run, ctx.people["v19"] = saved["run"], saved["v19"]
        for role in ("buyer", "seller"):  # resume the saved sessions (like a browser would)
            p = Person(ctx.client(), saved[role]["login"], saved[role]["secret"],
                       saved[role]["csrf"])
            p.http.cookies.update(saved[role]["cookies"])
            ctx.people[role] = p
    note = {"v19-setup": v19_setup, "v19-decide": v19_decide,
            "v19-finish": lambda c: v19_finish(c, 40)}[a.phase](ctx)
    print(f"V19 [{a.phase}]: {note}")
    STATE.write_text(json.dumps({"run": ctx.run, "v19": ctx.people["v19"], **{
        r: {"login": ctx.people[r].login, "secret": ctx.people[r].secret,
            "csrf": ctx.people[r].csrf, "cookies": dict(ctx.people[r].http.cookies)}
        for r in ("buyer", "seller")}}), encoding="utf-8")
    if a.phase == "v19-finish" and a.out:
        write(a.out, {"V19": (True, note)}, f"Run `{ctx.run}` (V19)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
