/** T142 — S2 multipart delivery (policy hint from the snapshot) and B4 confirmation. */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { ESCROW_ID, makeAttempt, makeEscrow, makeMe, problem } from "../../test/fixtures";
import { API, capture, type Captured, type Multipart, renderApp } from "../../test/render";
import { server } from "../../test/server";

describe("S2 record delivery", () => {
  it("uploads explanation + files as multipart", async () => {
    const calls: Captured[] = [];
    let current = makeEscrow({ my_role: "SELLER", state: "HELD", allowed_actions: ["RECORD_DELIVERY"],
      policy_snapshot: { version: 1, evidence_required: true } });
    server.use(
      http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(current)),
      http.post(`${API}/escrows/${ESCROW_ID}/delivery`, async ({ request }) => {
        calls.push(await capture(request));
        current = makeEscrow({ my_role: "SELLER", state: "DELIVERED", delivery: {
          id: "d", description: "Delivered", recorded_at: "2026-11-25T09:00:00Z", files: [] } });
        return HttpResponse.json(current);
      }),
    );
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    const user = userEvent.setup();
    expect(await screen.findByText(/requires at least one evidence file/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Delivery explanation"), "Delivered");
    await user.upload(screen.getByLabelText(/Evidence files/), new File(["%PDF"], "proof.pdf", { type: "application/pdf" }));
    await user.click(screen.getByRole("button", { name: "Record delivery" }));
    expect(await screen.findAllByText("Delivered")).not.toHaveLength(0);
    const body = calls[0]!.body as Multipart;
    expect(calls[0]!.headers.get("content-type")).toMatch(/^multipart\/form-data; boundary=/);
    expect(body.fields.explanation).toBe("Delivered");
    expect(body.files).toEqual([
      { field: "files", filename: "proof.pdf", type: "application/pdf", content: "%PDF" }]);
  });

  it("shows server validation (whole submission rejected)", async () => {
    server.use(
      http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(
        makeEscrow({ my_role: "SELLER", state: "HELD", allowed_actions: ["RECORD_DELIVERY"] }))),
      http.post(`${API}/escrows/${ESCROW_ID}/delivery`, () =>
        HttpResponse.json(problem(422, "FILE_TYPE_NOT_ALLOWED"), { status: 422 })),
    );
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Delivery explanation"), "Done");
    await user.click(screen.getByRole("button", { name: "Record delivery" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only PDF, PNG, JPEG or plain-text files");
  });
});

describe("B4 confirm and release", () => {
  it("asks for confirmation, then shows release pending (not released)", async () => {
    const calls: Captured[] = [];
    let current = makeEscrow({ state: "DELIVERED", allowed_actions: ["CONFIRM_RELEASE", "PROPOSE_REFUND"] });
    server.use(
      http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(current)),
      http.post(`${API}/escrows/${ESCROW_ID}/release`, async ({ request }) => {
        calls.push(await capture(request));
        current = makeEscrow({ state: "RELEASE_PENDING", payment_status: {
          current_attempt: makeAttempt({ kind: "RELEASE", reference: "PAY-REL1" }), is_pending: true } });
        return HttpResponse.json(current, { status: 202 });
      }),
    );
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Accept and release funds…" }));
    const dialog = screen.getByRole("dialog", { name: "Release the funds to the Seller?" });
    expect(dialog).toHaveTextContent("cannot be undone");
    await user.click(screen.getByRole("button", { name: "Release funds" }));
    expect(await screen.findByText(/Awaiting provider confirmation — ref PAY-REL1/)).toBeInTheDocument();
    expect(screen.getByText("Release pending")).toBeInTheDocument();
    expect(calls).toHaveLength(1);
  });
});
