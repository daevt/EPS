/** T144 — U5/U6 UI: opening, revisioned evidence with downloads, form hidden once RESOLVED. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { Dispute, EscrowDetail } from "../../api/types";
import { ESCROW_ID, makeDispute, makeEscrow, makeMe } from "../../test/fixtures";
import { API, capture, type Captured, type Multipart, renderApp } from "../../test/render";
import { server } from "../../test/server";

const DISPUTE_ID = makeDispute().id;

function serve(escrow: EscrowDetail, dispute: Dispute) {
  server.use(
    http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(escrow)),
    http.get(`${API}/disputes/${DISPUTE_ID}`, () => HttpResponse.json(dispute)),
  );
}

describe("dispute UI", () => {
  it("opens a dispute with proof and goes to the dispute page", async () => {
    const calls: Captured[] = [];
    let escrow = makeEscrow({ state: "HELD", allowed_actions: ["PROPOSE_REFUND", "OPEN_DISPUTE"] });
    server.use(
      http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(escrow)),
      http.post(`${API}/escrows/${ESCROW_ID}/dispute`, async ({ request }) => {
        calls.push(await capture(request));
        escrow = makeEscrow({ state: "HELD", has_open_dispute: true, dispute: { id: DISPUTE_ID, status: "OPEN" },
          allowed_actions: ["SUBMIT_EVIDENCE"] });
        return HttpResponse.json(makeDispute(), { status: 201 });
      }),
      http.get(`${API}/disputes/${DISPUTE_ID}`, () => HttpResponse.json(makeDispute())),
    );
    const { router } = renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Open a dispute…" }));
    await user.type(screen.getByLabelText("Reason"), "Never arrived");
    await user.type(screen.getByLabelText(/Explanation of your proof/), "Tracking");
    await user.click(screen.getByRole("button", { name: "Open dispute" }));
    await waitFor(() => expect(router.state.location.pathname).toBe(`/app/escrows/${ESCROW_ID}/dispute`));
    const body = calls[0]!.body as Multipart;
    expect(body.fields).toEqual({ reason: "Never arrived", explanation: "Tracking" });
    expect(await screen.findByText(/Current evidence revision: 1/)).toBeInTheDocument();
  });

  it("lists evidence by revision with author and file links, and appends new evidence", async () => {
    const calls: Captured[] = [];
    let dispute = makeDispute();
    serve(makeEscrow({ my_role: "SELLER", has_open_dispute: true, dispute: { id: DISPUTE_ID, status: "OPEN" },
      allowed_actions: ["SUBMIT_EVIDENCE"] }), dispute);
    server.use(
      http.get(`${API}/disputes/${DISPUTE_ID}`, () => HttpResponse.json(dispute)),
      http.post(`${API}/disputes/${DISPUTE_ID}/evidence`, async ({ request }) => {
        calls.push(await capture(request));
        const added = { id: "e2", revision: 2, author_role: "SELLER" as const, explanation: "Signed receipt",
          files: [], created_at: "2026-11-25T10:00:00Z" };
        dispute = { ...dispute, evidence_revision: 2, evidence: [...dispute.evidence, added] };
        return HttpResponse.json(added, { status: 201 });
      }),
    );
    renderApp(`/app/escrows/${ESCROW_ID}/dispute`, { me: makeMe() });
    const first = await screen.findByTestId("evidence-1");
    expect(first).toHaveTextContent("Revision 1 · Buyer");
    expect(screen.getByRole("link", { name: "tracking.pdf" })).toHaveAttribute("href", "/api/v1/files/f1");
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Explanation"), "Signed receipt");
    await user.click(screen.getByRole("button", { name: "Submit evidence" }));
    expect(await screen.findByTestId("evidence-2")).toHaveTextContent("Revision 2 · Seller");
    expect((calls[0]!.body as Multipart).fields.explanation).toBe("Signed receipt");
  });

  it("hides the evidence form once RESOLVED and shows the decision", async () => {
    serve(
      makeEscrow({ state: "REFUND_PENDING", dispute: { id: DISPUTE_ID, status: "RESOLVED" }, allowed_actions: [] }),
      makeDispute({ status: "RESOLVED", resolved_at: "2026-11-25T11:00:00Z",
        decision: { outcome: "REFUND", reason: "No proof of delivery", reviewed_revision: 1, decided_at: "2026-11-25T11:00:00Z" } }),
    );
    renderApp(`/app/escrows/${ESCROW_ID}/dispute`, { me: makeMe() });
    expect(await screen.findByText(/Decision: full refund/)).toBeInTheDocument();
    expect(screen.getByText(/No proof of delivery/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Submit evidence" })).not.toBeInTheDocument();
  });
});
