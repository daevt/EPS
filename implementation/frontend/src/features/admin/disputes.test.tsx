/** T146 — A1 UI: review context, decision submits reviewed_revision, stale revision reloads
 * and highlights new evidence, no split/partial option. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { AdminDisputeReview } from "../../api/types";
import { makeDispute, makeEscrow, makeMe, problem } from "../../test/fixtures";
import { API, capture, type Captured, renderApp } from "../../test/render";
import { server } from "../../test/server";

const ADMIN = makeMe("ADMIN", ["DISPUTE_RESOLVE"]);
const DID = makeDispute().id;

function review(overrides: Partial<AdminDisputeReview> = {}): AdminDisputeReview {
  return {
    dispute: makeDispute(),
    escrow: makeEscrow({ my_role: null, state: "DELIVERED", delivery: {
      id: "d", description: "Left at the door", recorded_at: "2026-11-25T08:00:00Z", files: [] } }),
    attempts: [],
    ...overrides,
  };
}

describe("admin dispute queue and review", () => {
  it("queue lists open disputes", async () => {
    server.use(http.get(`${API}/admin/disputes`, ({ request }) => {
      expect(new URL(request.url).searchParams.get("status")).toBe("OPEN");
      return HttpResponse.json([makeDispute()]);
    }));
    renderApp("/admin/disputes", { me: ADMIN });
    expect(await screen.findByRole("link", { name: /Dispute opened by the Buyer/ })).toHaveAttribute(
      "href", `/admin/disputes/${DID}`);
  });

  it("shows agreement, delivery context and evidence; only full release/refund exist", async () => {
    server.use(http.get(`${API}/admin/disputes/${DID}`, () => HttpResponse.json(review())));
    renderApp(`/admin/disputes/${DID}`, { me: ADMIN });
    expect(await screen.findByText("Left at the door")).toBeInTheDocument();
    expect(screen.getByText(/Evidence \(current revision 1\)/)).toBeInTheDocument();
    const outcomes = within(screen.getByRole("group", { name: "Outcome" })).getAllByRole("radio");
    expect(outcomes).toHaveLength(2);
    expect(screen.queryByText(/split|partial/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("spinbutton")).not.toBeInTheDocument(); // no amount input
  });

  it("decides with the reviewed revision; stale revision reloads and highlights", async () => {
    const calls: Captured[] = [];
    let data = review();
    server.use(
      http.get(`${API}/admin/disputes/${DID}`, () => HttpResponse.json(data)),
      http.post(`${API}/admin/disputes/${DID}/decision`, async ({ request }) => {
        const c = await capture(request);
        calls.push(c);
        if ((c.body as { reviewed_revision: number }).reviewed_revision === 1) {
          data = review({ dispute: makeDispute({ evidence_revision: 2, evidence: [
            ...makeDispute().evidence,
            { id: "e2", revision: 2, author_role: "SELLER", explanation: "Late proof", files: [], created_at: "2026-11-25T10:00:00Z" },
          ] }) });
          return HttpResponse.json(problem(409, "STALE_EVIDENCE_REVISION"), { status: 409 });
        }
        return HttpResponse.json(makeEscrow({ state: "REFUND_PENDING" }), { status: 202 });
      }),
    );
    renderApp(`/admin/disputes/${DID}`, { me: ADMIN });
    const user = userEvent.setup();
    await user.click(await screen.findByLabelText(/Full refund to the Buyer/));
    await user.type(screen.getByLabelText(/Reason \(recorded/), "No delivery proof");
    await user.click(screen.getByRole("button", { name: "Decide (reviewed revision 1)" }));
    await user.click(screen.getByRole("button", { name: "Record decision" }));

    expect(await screen.findByText(/New evidence arrived after revision 1/)).toBeInTheDocument();
    expect(await screen.findByTestId("evidence-2")).toHaveTextContent("New since your review");
    expect(screen.getByTestId("evidence-1")).not.toHaveTextContent("New since your review");

    await user.click(screen.getByRole("button", { name: "Decide (reviewed revision 2)" }));
    await user.click(screen.getByRole("button", { name: "Record decision" }));
    expect(calls.map((c) => (c.body as { reviewed_revision: number }).reviewed_revision)).toEqual([1, 2]);
    expect(calls[1]!.body).toEqual({ outcome: "REFUND", reason: "No delivery proof", reviewed_revision: 2 });
    // a fresh Idempotency-Key for the second (different) request body
    expect(calls[0]!.headers.get("Idempotency-Key")).not.toBe(calls[1]!.headers.get("Idempotency-Key"));
  });
});
