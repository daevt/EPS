/** T140 — the ActionPanel renders ONLY allowed_actions; detail polls while payment pending. */
import { act, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createQueryClient } from "../../api/queryClient";
import type { AllowedAction } from "../../api/types";
import { ESCROW_ID, makeAttempt, makeEscrow, makeMe } from "../../test/fixtures";
import { API, renderApp } from "../../test/render";
import { server } from "../../test/server";
import { ActionPanel } from "./ActionPanel";

/** What each allowed action must render (and nothing else may). */
const CONTROLS: Record<AllowedAction, RegExp> = {
  ACCEPT_TERMS: /^Accept terms$/,
  REJECT_TERMS: /^Reject…$/,
  CANCEL: /^Cancel escrow…$/,
  FUND: /^Request funding$/,
  RECORD_DELIVERY: /^Record delivery$/,
  CONFIRM_RELEASE: /^Accept and release funds…$/,
  PROPOSE_REFUND: /^Propose full refund$/,
  WITHDRAW_REFUND: /^Withdraw my proposal$/,
  RESPOND_REFUND: /^Accept full refund$/,
  OPEN_DISPUTE: /^Open a dispute…$/,
  SUBMIT_EVIDENCE: /^Add dispute evidence$/,
};
const ALL = Object.keys(CONTROLS) as AllowedAction[];

function renderPanel(allowed: AllowedAction[]) {
  const pending = makeEscrow().refund_proposal;
  const escrow = makeEscrow({
    allowed_actions: allowed,
    refund_proposal: allowed.some((a) => a === "WITHDRAW_REFUND" || a === "RESPOND_REFUND")
      ? { id: "p1", proposer_role: "SELLER", reason: "r", status: "PENDING", created_at: "2026-11-25T09:00:00Z" }
      : pending,
  });
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter>
        <ActionPanel escrow={escrow} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("ActionPanel", () => {
  it("shows nothing actionable for an empty list", () => {
    renderPanel([]);
    expect(screen.getByTestId("no-actions")).toBeInTheDocument();
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });

  it.each(ALL)("renders %s and no control for any other action", (action) => {
    renderPanel([action]);
    const names = [...screen.queryAllByRole("button"), ...screen.queryAllByRole("link")].map(
      (el) => el.textContent?.trim() ?? "");
    expect(names.some((n) => CONTROLS[action].test(n))).toBe(true);
    for (const other of ALL.filter((a) => a !== action)) {
      // REJECT_TERMS/ACCEPT_TERMS share a section but each button is gated separately.
      expect(names.some((n) => CONTROLS[other].test(n))).toBe(false);
    }
  });

  it("renders several allowed actions together", () => {
    renderPanel(["CONFIRM_RELEASE", "PROPOSE_REFUND", "OPEN_DISPUTE"]);
    expect(screen.getByRole("button", { name: "Accept and release funds…" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Propose full refund" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open a dispute…" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Request funding" })).not.toBeInTheDocument();
  });
});

describe("EscrowDetailPage polling", () => {
  afterEach(() => vi.useRealTimers());

  it("refetches every 3 s while the payment is pending and stops when final", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let calls = 0;
    server.use(http.get(`${API}/escrows/${ESCROW_ID}`, () => {
      calls += 1;
      const final = calls >= 3;
      return HttpResponse.json(makeEscrow({
        state: final ? "HELD" : "FUNDING_PENDING",
        payment_status: {
          current_attempt: makeAttempt({ status: final ? "SUCCEEDED" : "PENDING" }),
          is_pending: !final,
        },
      }));
    }));
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    expect(await screen.findByText(/Awaiting provider confirmation — ref PAY-ABC123/)).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(3_100); });
    await act(async () => { await vi.advanceTimersByTimeAsync(3_100); });
    expect(await screen.findByText("Confirmed by the provider")).toBeInTheDocument();
    const settled = calls;
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(calls).toBe(settled); // no more polling once final
    expect(settled).toBe(3);
  });
});
