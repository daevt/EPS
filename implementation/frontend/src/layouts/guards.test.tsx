/** T135 — role-based navigation: guards use GET /auth/me; USER -> /app, ADMIN -> /admin. */
import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { makeMe } from "../test/fixtures";
import { API, renderApp } from "../test/render";
import { server } from "../test/server";

describe("route guards", () => {
  it("sends anonymous visitors to /login", async () => {
    const { router } = renderApp("/app/buying");
    await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("an Admin cannot open /app/*", async () => {
    const { router } = renderApp("/app/escrows/new", { me: makeMe("ADMIN", ["AUDIT_VIEW"]) });
    await waitFor(() => expect(router.state.location.pathname).toBe("/admin"));
  });

  it("a USER cannot open /admin/*", async () => {
    server.use(http.get(`${API}/escrows`, () => HttpResponse.json({ items: [], next_cursor: null })));
    const { router } = renderApp("/admin/audit", { me: makeMe("USER") });
    await waitFor(() => expect(router.state.location.pathname).toBe("/app"));
  });

  it("admin tiles and navigation show only permitted areas", async () => {
    renderApp("/admin", { me: makeMe("ADMIN", ["ANALYTICS_VIEW", "RECONCILE"]) });
    const nav = await screen.findByRole("navigation", { name: "Admin" });
    expect(nav).toHaveTextContent("Analytics");
    expect(nav).toHaveTextContent("Reconciliation");
    expect(nav).not.toHaveTextContent("Disputes");
    expect(nav).not.toHaveTextContent("Policy");
    expect(nav).not.toHaveTextContent("Audit trail");
  });

  it("an Admin without the permission sees a not-available page", async () => {
    renderApp("/admin/policy", { me: makeMe("ADMIN", ["AUDIT_VIEW"]) });
    expect(await screen.findByText(/does not have the POLICY_MANAGE permission/)).toBeInTheDocument();
  });

  it("every layout shows the simulated banner", async () => {
    renderApp("/");
    expect(await screen.findByRole("note")).toHaveTextContent(/simulation/i);
  });
});
