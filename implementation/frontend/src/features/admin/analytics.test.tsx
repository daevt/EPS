/** T148 — A3 UI: simulated label, per-state table, pending shown apart from final. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { Analytics } from "../../api/types";
import { makeMe, problem } from "../../test/fixtures";
import { API, renderApp } from "../../test/render";
import { server } from "../../test/server";

const DATA: Analytics = {
  observed_at: "2026-11-25T09:00:00Z",
  simulated: true,
  filters: {},
  by_state: [
    { state: "FUNDING_PENDING", count: 1, amount_vnd: 2_000 },
    { state: "HELD", count: 2, amount_vnd: 30_000 },
    { state: "RELEASED", count: 1, amount_vnd: 700 },
  ],
  held_amount_vnd: 30_000,
  pending_funding_amount_vnd: 2_000,
  released_amount_vnd: 700,
  refunded_amount_vnd: 0,
};

describe("analytics page", () => {
  it("shows simulated totals with pending funding separate from held and final", async () => {
    const seen: URLSearchParams[] = [];
    server.use(http.get(`${API}/admin/analytics`, ({ request }) => {
      seen.push(new URL(request.url).searchParams);
      return HttpResponse.json(DATA);
    }));
    renderApp("/admin/analytics", { me: makeMe("ADMIN", ["ANALYTICS_VIEW"]) });
    expect(await screen.findByText("Simulated data")).toBeInTheDocument();
    expect(screen.getByTestId("held")).toHaveTextContent(/30\.000/);
    expect(screen.getByTestId("pending-funding")).toHaveTextContent(/2\.000/);
    expect(screen.getByTestId("pending-funding")).toHaveTextContent("not held");
    expect(screen.getByTestId("released")).toHaveTextContent("final");
    const row = screen.getByRole("cell", { name: "Funds held" }).closest("tr")!;
    expect(within(row).getByText("2")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Transaction type"), "SERVICES");
    await userEvent.click(screen.getByRole("button", { name: "Apply" }));
    await screen.findByText("Simulated data");
    expect(seen.at(-1)?.get("transaction_type")).toBe("SERVICES");
    expect(seen.at(-1)?.get("from")).toMatch(/T00:00:00Z$/);
  });

  it("shows an invalid interval problem", async () => {
    server.use(http.get(`${API}/admin/analytics`, () =>
      HttpResponse.json(problem(422, "INVALID_INTERVAL"), { status: 422 })));
    renderApp("/admin/analytics", { me: makeMe("ADMIN", ["ANALYTICS_VIEW"]) });
    expect(await screen.findByRole("alert")).toHaveTextContent("start of the period must be before");
  });
});
