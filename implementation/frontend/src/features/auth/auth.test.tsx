/** T137 — U1–U3 UI: registration does not create a session; problem codes are displayed. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { makeMe, problem } from "../../test/fixtures";
import { API, capture, type Captured, renderApp } from "../../test/render";
import { server } from "../../test/server";

const ENROLLMENT = {
  enrollment_token: "enrol-token",
  otpauth_uri: "otpauth://totp/EPS:new@demo.local?secret=ABC",
  qr_svg: "<svg xmlns='http://www.w3.org/2000/svg'></svg>",
  expires_at: "2026-11-25T10:00:00Z",
};

describe("registration (U1)", () => {
  it("registers, shows the server QR code, activates — without signing in", async () => {
    const calls: Captured[] = [];
    let meCalls = 0;
    server.use(
      http.post(`${API}/auth/register`, async ({ request }) => {
        calls.push(await capture(request));
        return HttpResponse.json(ENROLLMENT, { status: 201 });
      }),
      http.post(`${API}/auth/register/verify-mfa`, async ({ request }) => {
        calls.push(await capture(request));
        return HttpResponse.json({ status: "ACTIVE", login_identifier: "new@demo.local" });
      }),
    );
    const { router, queryClient } = renderApp("/register");
    server.use(http.get(`${API}/auth/me`, () => {
      meCalls += 1;
      return HttpResponse.json(problem(401, "UNAUTHENTICATED"), { status: 401 });
    }));
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email (login)"), "new@demo.local");
    await user.type(screen.getByLabelText("Display name"), "New User");
    await user.type(screen.getByLabelText("Password"), "Correct-Horse-9");
    await user.click(screen.getByRole("button", { name: /authenticator setup/ }));

    expect(await screen.findByAltText("Authenticator QR code")).toHaveAttribute(
      "src", expect.stringContaining("data:image/svg+xml"));
    expect(router.state.location.pathname).toBe("/register/verify");
    await user.type(screen.getByLabelText("Authenticator code"), "123456");
    await user.click(screen.getByRole("button", { name: "Activate account" }));

    expect(await screen.findByRole("heading", { name: "Account activated" })).toBeInTheDocument();
    expect(calls[0]!.body).toEqual({ login_identifier: "new@demo.local", display_name: "New User", password: "Correct-Horse-9" });
    expect(calls[1]!.body).toEqual({ enrollment_token: "enrol-token", code: "123456" });
    expect(queryClient.getQueryData(["me"])).toBeNull(); // no session after registration
    expect(meCalls).toBe(0);
  });

  it("maps validation problems to fields", async () => {
    server.use(http.post(`${API}/auth/register`, () => HttpResponse.json(
      problem(422, "VALIDATION_FAILED", { errors: [{ field: "password", message: "too short" }] }),
      { status: 422 })));
    renderApp("/register");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email (login)"), "x@demo.local");
    await user.click(screen.getByRole("button", { name: /authenticator setup/ }));
    expect(await screen.findByText("too short")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-invalid", "true");
  });

  it("verify page without a registration in progress points back to register", async () => {
    renderApp("/register/verify");
    expect(await screen.findByRole("link", { name: "Start registration" })).toBeInTheDocument();
  });
});

describe("login (U2)", () => {
  async function startLogin() {
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email (login)"), "buyer@demo.local");
    await user.type(screen.getByLabelText("Password"), "Correct-Horse-9");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    return user;
  }

  it("password then authenticator code lands in the workspace", async () => {
    server.use(
      http.post(`${API}/auth/login`, () => HttpResponse.json({ challenge_token: "ch-1", expires_at: "2026-11-25T10:00:00Z" })),
      http.post(`${API}/auth/login/mfa`, () => HttpResponse.json(makeMe("USER"))),
      http.get(`${API}/escrows`, () => HttpResponse.json({ items: [], next_cursor: null })),
    );
    const { router } = renderApp("/login");
    const user = await startLogin();
    await user.type(await screen.findByLabelText("Authenticator code"), "654321");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/app"));
  });

  it("an Admin lands in /admin", async () => {
    server.use(
      http.post(`${API}/auth/login`, () => HttpResponse.json({ challenge_token: "ch-1", expires_at: "x" })),
      http.post(`${API}/auth/login/mfa`, () => HttpResponse.json(makeMe("ADMIN", ["AUDIT_VIEW"]))),
    );
    const { router } = renderApp("/login");
    const user = await startLogin();
    await user.type(await screen.findByLabelText("Authenticator code"), "654321");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/admin"));
  });

  it.each([
    [401, "INVALID_CREDENTIALS", "The login or password is incorrect."],
    [423, "ACCOUNT_LOCKED", "locked for 15 minutes"],
  ])("shows %s %s", async (status, code, text) => {
    server.use(http.post(`${API}/auth/login`, () => HttpResponse.json(problem(status, code), { status })));
    renderApp("/login");
    await startLogin();
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
  });

  it("shows an invalid authenticator code", async () => {
    server.use(
      http.post(`${API}/auth/login`, () => HttpResponse.json({ challenge_token: "ch-1", expires_at: "x" })),
      http.post(`${API}/auth/login/mfa`, () => HttpResponse.json(problem(401, "MFA_INVALID"), { status: 401 })),
    );
    renderApp("/login");
    const user = await startLogin();
    await user.type(await screen.findByLabelText("Authenticator code"), "000000");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("authenticator code is not valid");
  });

  it("sign out ends the session and returns to /login", async () => {
    server.use(
      http.post(`${API}/auth/logout`, () => new HttpResponse(null, { status: 204 })),
      http.get(`${API}/escrows`, () => HttpResponse.json({ items: [], next_cursor: null })),
    );
    const { router } = renderApp("/app", { me: makeMe("USER") });
    await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
  });
});
