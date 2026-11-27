/** T141 — S1, B2, B3 forms. Funding shows a pending state, never success. */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { EscrowDetail } from "../../../api/types";
import { ESCROW_ID, makeAttempt, makeEscrow, makeMe } from "../../../test/fixtures";
import { API, capture, type Captured, renderApp } from "../../../test/render";
import { server } from "../../../test/server";

function serve(initial: EscrowDetail, path: string, after: EscrowDetail, calls: Captured[], status = 200) {
  let current = initial;
  server.use(
    http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(current)),
    http.post(`${API}/escrows/${ESCROW_ID}/${path}`, async ({ request }) => {
      calls.push(await capture(request));
      current = after;
      return HttpResponse.json(after, { status });
    }),
  );
}

describe("S1 respond to terms", () => {
  it("accepts", async () => {
    const calls: Captured[] = [];
    serve(makeEscrow({ my_role: "SELLER", allowed_actions: ["ACCEPT_TERMS", "REJECT_TERMS"] }), "seller-response",
      makeEscrow({ my_role: "SELLER", state: "AWAITING_FUNDING" }), calls);
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    await userEvent.click(await screen.findByRole("button", { name: "Accept terms" }));
    expect(await screen.findByText("Awaiting funding")).toBeInTheDocument();
    expect(calls[0]!.body).toEqual({ decision: "ACCEPT" });
    expect(calls[0]!.headers.get("Idempotency-Key")).toBeTruthy();
  });

  it("rejecting requires a reason", async () => {
    const calls: Captured[] = [];
    serve(makeEscrow({ my_role: "SELLER", allowed_actions: ["ACCEPT_TERMS", "REJECT_TERMS"] }), "seller-response",
      makeEscrow({ state: "CANCELLED" }), calls);
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Reject…" }));
    const submit = screen.getByRole("button", { name: "Reject terms" });
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText("Reason for rejecting"), "Price too low");
    await user.click(submit);
    expect(await screen.findByText("Cancelled")).toBeInTheDocument();
    expect(calls[0]!.body).toEqual({ decision: "REJECT", reason: "Price too low" });
  });
});

describe("B2 cancel", () => {
  it("cancels with a reason", async () => {
    const calls: Captured[] = [];
    serve(makeEscrow({ allowed_actions: ["CANCEL"] }), "cancel", makeEscrow({ state: "CANCELLED" }), calls);
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Cancel escrow…" }));
    await user.type(screen.getByLabelText("Reason for cancelling"), "Changed my mind");
    await user.click(screen.getByRole("button", { name: "Cancel escrow" }));
    expect(await screen.findByText("Cancelled")).toBeInTheDocument();
    expect(calls[0]!.body).toEqual({ reason: "Changed my mind" });
  });
});

describe("B3 fund", () => {
  it("needs the explicit terms confirmation and then shows pending, not paid", async () => {
    const calls: Captured[] = [];
    const pending = makeEscrow({
      state: "FUNDING_PENDING",
      payment_status: { current_attempt: makeAttempt({ provider: "GATEWAY" }), is_pending: true },
    });
    serve(makeEscrow({ state: "AWAITING_FUNDING", allowed_actions: ["FUND", "CANCEL"] }), "funding", pending, calls, 202);
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    const user = userEvent.setup();
    const submit = await screen.findByRole("button", { name: "Request funding" });
    expect(submit).toBeDisabled();
    await user.click(screen.getByLabelText("Simulated Payment Gateway"));
    await user.click(screen.getByLabelText(/I confirm the escrow terms/));
    await user.click(submit);
    expect(await screen.findByText(/Awaiting provider confirmation — ref PAY-ABC123/)).toBeInTheDocument();
    expect(screen.getByText("Funding pending")).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/\bpaid\b/i);
    expect(calls[0]!.body).toEqual({ provider: "GATEWAY", terms_confirmed: true });
  });
});
