/** T139 — B1 form: digits-only amount, idempotent submit, server errors mapped to fields. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { ESCROW_ID, makeEscrow, makeMe, problem } from "../../test/fixtures";
import { API, capture, type Captured, renderApp } from "../../test/render";
import { server } from "../../test/server";

async function fill(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText("Seller login (email)"), "seller@demo.local");
  await user.click(screen.getByLabelText("Services"));
  await user.type(screen.getByLabelText("Amount (VND, whole number)"), "25a00.000");
  await user.type(screen.getByLabelText("What will be delivered"), "Logo design");
  await user.type(screen.getByLabelText("Acceptance criteria"), "3 drafts");
}

describe("create escrow", () => {
  it("submits whole VND with an Idempotency-Key and opens the new escrow", async () => {
    const calls: Captured[] = [];
    server.use(
      http.post(`${API}/escrows`, async ({ request }) => {
        calls.push(await capture(request));
        return HttpResponse.json(makeEscrow(), { status: 201 });
      }),
      http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(makeEscrow())),
    );
    const { router } = renderApp("/app/escrows/new", { me: makeMe() });
    const user = userEvent.setup();
    await fill(user);
    expect(screen.getByLabelText("Amount (VND, whole number)")).toHaveValue("2500000");
    await user.click(screen.getByRole("button", { name: "Create escrow" }));
    await waitFor(() => expect(router.state.location.pathname).toBe(`/app/escrows/${ESCROW_ID}`));
    expect(calls[0]!.body).toEqual({
      seller_login_identifier: "seller@demo.local",
      transaction_type: "SERVICES",
      amount_vnd: 2_500_000,
      deliverable_description: "Logo design",
      acceptance_criteria: "3 drafts",
    });
    expect(calls[0]!.headers.get("Idempotency-Key")).toMatch(/[0-9a-f-]{36}/);
    expect(calls[0]!.headers.get("X-CSRF-Token")).toBe("test-csrf-token");
  });

  it("shows server validation on the matching field", async () => {
    server.use(http.post(`${API}/escrows`, () => HttpResponse.json(problem(422, "UNKNOWN_SELLER"), { status: 422 })));
    renderApp("/app/escrows/new", { me: makeMe() });
    const user = userEvent.setup();
    await fill(user);
    await user.click(screen.getByRole("button", { name: "Create escrow" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No active account matches that Seller login.");
    expect(screen.getByLabelText("Seller login (email)")).toHaveAttribute("aria-invalid", "true");
  });

  it("maps field errors from VALIDATION_FAILED", async () => {
    server.use(http.post(`${API}/escrows`, () => HttpResponse.json(
      problem(422, "VALIDATION_FAILED", { errors: [{ field: "acceptance_criteria", message: "required" }] }),
      { status: 422 })));
    renderApp("/app/escrows/new", { me: makeMe() });
    await userEvent.click(await screen.findByRole("button", { name: "Create escrow" }));
    expect(await screen.findByText("required")).toBeInTheDocument();
    expect(screen.getByLabelText("Acceptance criteria")).toHaveAttribute("aria-invalid", "true");
  });
});
