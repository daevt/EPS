/** T152 — cross-cutting frontend rules. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { requestFingerprint } from "../../api/client";
import { formatVnd } from "../../components/Money";
import { ESCROW_ID, makeAttempt, makeEscrow, makeMe, makeSummary, problem } from "../fixtures";
import { API, renderApp } from "../render";
import { server } from "../server";

describe("Idempotency-Key lifecycle (FR-028)", () => {
  it("reuses the key when the SAME request is retried, uses a new one when content changes", async () => {
    const keys: string[] = [];
    let attempt = 0;
    server.use(http.post(`${API}/escrows/${ESCROW_ID}/cancel`, ({ request }) => {
      keys.push(request.headers.get("Idempotency-Key") ?? "");
      attempt += 1;
      if (attempt <= 2) return HttpResponse.json(problem(503, "TEMPORARILY_UNAVAILABLE"), { status: 503 });
      return HttpResponse.json(makeEscrow({ state: "CANCELLED" }));
    }), http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(makeEscrow({ allowed_actions: ["CANCEL"] }))));
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Cancel escrow…" }));
    const reason = screen.getByLabelText("Reason for cancelling");
    await user.type(reason, "Changed my mind");
    const submit = screen.getByRole("button", { name: "Cancel escrow" });
    await user.click(submit); // fails (503)
    expect(await screen.findByRole("alert")).toHaveTextContent("temporarily unavailable");
    await user.click(submit); // same content retried -> SAME key
    await waitFor(() => expect(keys).toHaveLength(2));
    expect(keys[1]).toBe(keys[0]);
    await user.type(reason, "!"); // content changed -> NEW key
    await user.click(submit);
    await waitFor(() => expect(keys).toHaveLength(3));
    expect(keys[2]).not.toBe(keys[0]);
  });

  it("fingerprints ignore key order and identify files by metadata", () => {
    expect(requestFingerprint({ a: 1, b: 2 })).toBe(requestFingerprint({ b: 2, a: 1 }));
    const f1 = new File(["x"], "a.pdf", { lastModified: 1 });
    const f2 = new File(["y"], "b.pdf", { lastModified: 1 });
    expect(requestFingerprint({ files: [f1] })).not.toBe(requestFingerprint({ files: [f2] }));
  });
});

describe("session expiry", () => {
  it("a 401 on any request sends the user to /login", async () => {
    server.use(http.get(`${API}/escrows`, () => HttpResponse.json(problem(401, "UNAUTHENTICATED"), { status: 401 })));
    const { router } = renderApp("/app/buying", { me: makeMe() });
    await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
  });
});

describe("money and pending display", () => {
  it("Money uses vi-VN VND formatting of integers", () => {
    expect(formatVnd(1_234_567).replace(/\s/g, " ")).toBe("1.234.567 ₫");
  });

  it("a pending payment is never labelled paid on the list or the detail page", async () => {
    server.use(
      http.get(`${API}/escrows`, () => HttpResponse.json({
        items: [makeSummary({ state: "FUNDING_PENDING", allowed_actions: [] })], next_cursor: null })),
      http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(makeEscrow({
        state: "FUNDING_PENDING",
        payment_status: { current_attempt: makeAttempt({ status: "UNKNOWN" }), is_pending: true } }))),
    );
    const { router } = renderApp("/app/buying", { me: makeMe() });
    expect(await screen.findByText("Funding pending")).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/\bpaid\b/i);
    await router.navigate(`/app/escrows/${ESCROW_ID}`);
    expect(await screen.findByText(/Awaiting provider confirmation — ref PAY-ABC123/)).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/\bpaid\b/i);
  });
});

describe("problem codes", () => {
  it("are rendered as human text with the correlation reference", async () => {
    server.use(
      http.get(`${API}/escrows/${ESCROW_ID}`, () => HttpResponse.json(makeEscrow({ state: "DELIVERED", allowed_actions: ["CONFIRM_RELEASE"] }))),
      http.post(`${API}/escrows/${ESCROW_ID}/release`, () => HttpResponse.json(problem(409, "BLOCKED_BY_DISPUTE"), { status: 409 })),
    );
    renderApp(`/app/escrows/${ESCROW_ID}`, { me: makeMe() });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Accept and release funds…" }));
    await user.click(screen.getByRole("button", { name: "Release funds" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("An open dispute blocks this action.");
    expect(alert).toHaveTextContent("corr-1234");
  });
});
