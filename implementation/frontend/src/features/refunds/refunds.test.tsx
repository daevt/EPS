/** T143 — U7/U8 gated by allowed_actions; a self-approval button never renders. */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { EscrowDetail } from "../../api/types";
import { ESCROW_ID, makeAttempt, makeEscrow, makeMe } from "../../test/fixtures";
import { API, capture, type Captured, renderApp } from "../../test/render";
import { server } from "../../test/server";

const PENDING = { id: "p1", proposer_role: "BUYER" as const, reason: "Damaged", status: "PENDING" as const,
  created_at: "2026-11-25T09:00:00Z" };

function serveDetail(escrow: EscrowDetail) {
  server.use(http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(escrow)));
}

describe("refund panel", () => {
  it("proposer can withdraw but has no accept/reject (no self-approval)", async () => {
    serveDetail(makeEscrow({ state: "HELD", refund_proposal: PENDING, has_pending_refund_proposal: true,
      allowed_actions: ["WITHDRAW_REFUND", "OPEN_DISPUTE"] }));
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    expect(await screen.findByRole("button", { name: "Withdraw my proposal" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Accept full refund" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reject proposal" })).not.toBeInTheDocument();
  });

  it("counterpart accepts -> refund pending to the original source", async () => {
    const calls: Captured[] = [];
    let current = makeEscrow({ my_role: "SELLER", state: "HELD", refund_proposal: PENDING,
      allowed_actions: ["RESPOND_REFUND", "OPEN_DISPUTE"] });
    server.use(
      http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(current)),
      http.post(`${API}/escrows/${ESCROW_ID}/refund-proposals/p1/response`, async ({ request }) => {
        calls.push(await capture(request));
        current = makeEscrow({ my_role: "SELLER", state: "REFUND_PENDING",
          refund_proposal: { ...PENDING, status: "APPROVED" },
          payment_status: { current_attempt: makeAttempt({ kind: "REFUND" }), is_pending: true } });
        return HttpResponse.json(current, { status: 202 });
      }),
    );
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    expect(screen.queryByRole("button", { name: "Withdraw my proposal" })).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Accept full refund" }));
    expect(await screen.findByText("Refund pending")).toBeInTheDocument();
    expect(screen.getByText(/Awaiting provider confirmation/)).toBeInTheDocument();
    expect(calls[0]!.body).toEqual({ decision: "ACCEPT" });
  });

  it("proposes with a reason (full refund only: no amount field)", async () => {
    const calls: Captured[] = [];
    serveDetail(makeEscrow({ state: "HELD", allowed_actions: ["PROPOSE_REFUND", "OPEN_DISPUTE"] }));
    server.use(http.post(`${API}/escrows/${ESCROW_ID}/refund-proposals`, async ({ request }) => {
      calls.push(await capture(request));
      return HttpResponse.json(PENDING, { status: 201 });
    }));
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Reason for proposing a full refund"), "Damaged");
    expect(screen.queryByLabelText(/amount/i)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Propose full refund" }));
    await screen.findByLabelText("Reason for proposing a full refund");
    expect(calls[0]!.body).toEqual({ reason: "Damaged" });
  });
});
