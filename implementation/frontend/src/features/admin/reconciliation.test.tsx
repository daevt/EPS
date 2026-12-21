/** T150 — A5 UI: query provider, retry only when retry_allowed (reason required), read-only
 * flags, and no "mark successful" control (A5-AC6). */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { ReconciliationResult } from "../../api/types";
import { makeAttempt, makeMe } from "../../test/fixtures";
import { API, capture, type Captured, renderApp } from "../../test/render";
import { server } from "../../test/server";

const FAILED = makeAttempt({ id: "a1", reference: "PAY-REL1", kind: "RELEASE", status: "FAILED" });

function result(overrides: Partial<ReconciliationResult>): ReconciliationResult {
  return { attempt: FAILED, provider_reported_status: "FAILED", outcome: "DUPLICATE",
    escrow_state: "RELEASE_PENDING", retry_allowed: true, ...overrides };
}

describe("reconciliation page", () => {
  it("queries, then retries with a mandatory reason; never offers manual success", async () => {
    const calls: Captured[] = [];
    server.use(
      http.get(`${API}/admin/payment-attempts`, () => HttpResponse.json([FAILED])),
      http.get(`${API}/admin/reconciliation-flags`, () => HttpResponse.json([
        { id: "f1", provider: "BANK", attempt_reference: "PAY-X", reason: "MISMATCH", status: "OPEN",
          occurrence_count: 1, created_at: "2026-11-25T09:00:00Z", last_seen_at: "2026-11-25T09:00:00Z", closed_at: null }])),
      http.post(`${API}/admin/payment-attempts/a1/status-query`, () => HttpResponse.json(result({}))),
      http.post(`${API}/admin/payment-attempts/a1/retry`, async ({ request }) => {
        calls.push(await capture(request));
        return HttpResponse.json(makeAttempt({ id: "a2", reference: "PAY-REL2", kind: "RELEASE", retry_of: "a1" }), { status: 202 });
      }),
    );
    renderApp("/admin/reconciliation", { me: makeMe("ADMIN", ["RECONCILE"]) });
    const user = userEvent.setup();
    expect(await screen.findByText(/MISMATCH · BANK · PAY-X · OPEN/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Retry payout/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Query provider" }));
    expect(await screen.findByText(/Already final/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry payout…" }));
    const submit = screen.getByRole("button", { name: "Retry same payout" });
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText("Reason for the retry"), "Bank confirmed failure");
    await user.click(submit);
    await screen.findByRole("button", { name: "Query provider" });
    expect(calls[0]!.body).toEqual({ reason: "Bank confirmed failure" });
    const labels = screen.getAllByRole("button").map((b) => b.textContent ?? "");
    expect(labels.filter((l) => /success|succeed|mark|dismiss|resolve/i.test(l))).toEqual([]);
  });

  it("no retry offered while the result is unknown", async () => {
    const unknown = makeAttempt({ id: "a1", kind: "RELEASE", status: "UNKNOWN" });
    server.use(
      http.get(`${API}/admin/payment-attempts`, () => HttpResponse.json([unknown])),
      http.get(`${API}/admin/reconciliation-flags`, () => HttpResponse.json([])),
      http.post(`${API}/admin/payment-attempts/a1/status-query`, () => HttpResponse.json(
        result({ attempt: unknown, outcome: "UNAVAILABLE", provider_reported_status: "TIMEOUT", retry_allowed: false }))),
    );
    renderApp("/admin/reconciliation", { me: makeMe("ADMIN", ["RECONCILE"]) });
    await userEvent.click(await screen.findByRole("button", { name: "Query provider" }));
    expect(await screen.findByText(/could not be reached. Nothing changed/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Retry payout/ })).not.toBeInTheDocument();
  });
});
