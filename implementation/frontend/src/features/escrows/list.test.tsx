/** T138 — U4 lists: Buyer/Seller workspaces with role + state filters, cursor paging,
 * empty state; /app overview shows escrows needing action. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { makeMe, makeSummary } from "../../test/fixtures";
import { API, renderApp } from "../../test/render";
import { server } from "../../test/server";

describe("escrow lists", () => {
  it("buying page asks for role=BUYER and pages with the cursor", async () => {
    const seen: URLSearchParams[] = [];
    server.use(http.get(`${API}/escrows`, ({ request }) => {
      const params = new URL(request.url).searchParams;
      seen.push(params);
      if (!params.get("cursor")) {
        return HttpResponse.json({ items: [makeSummary({ id: "a", reference: "ESC-A" })], next_cursor: "c1" });
      }
      return HttpResponse.json({ items: [makeSummary({ id: "b", reference: "ESC-B", state: "HELD" })], next_cursor: null });
    }));
    renderApp("/app/buying", { me: makeMe() });
    expect(await screen.findByRole("link", { name: "ESC-A" })).toHaveAttribute("href", "/app/escrows/a");
    await userEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByRole("link", { name: "ESC-B" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
    expect(seen[0]!.get("role")).toBe("BUYER");
    expect(seen[1]!.get("cursor")).toBe("c1");
  });

  it("selling page filters by role=SELLER and state", async () => {
    const seen: URLSearchParams[] = [];
    server.use(http.get(`${API}/escrows`, ({ request }) => {
      seen.push(new URL(request.url).searchParams);
      return HttpResponse.json({ items: [], next_cursor: null });
    }));
    renderApp("/app/selling", { me: makeMe() });
    expect(await screen.findByText(/No escrows where you are the Seller/)).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("State"), "HELD");
    expect(await screen.findByText(/in this state/)).toBeInTheDocument();
    expect(seen.at(-1)?.get("role")).toBe("SELLER");
    expect(seen.at(-1)?.get("state")).toBe("HELD");
  });

  it("shows amounts as VND and dispute/proposal markers", async () => {
    server.use(http.get(`${API}/escrows`, () => HttpResponse.json({
      items: [makeSummary({ has_open_dispute: true, amount_vnd: 1_000 })], next_cursor: null })));
    renderApp("/app/buying", { me: makeMe() });
    const row = (await screen.findByRole("link", { name: "ESC-0001" })).closest("tr")!;
    expect(within(row).getByText(/1\.000/)).toBeInTheDocument();
    expect(within(row).getByText("Dispute open")).toBeInTheDocument();
  });

  it("overview lists only escrows with allowed actions", async () => {
    server.use(http.get(`${API}/escrows`, () => HttpResponse.json({
      items: [
        makeSummary({ id: "x", reference: "ESC-ACT", allowed_actions: ["FUND"] }),
        makeSummary({ id: "y", reference: "ESC-WAIT", allowed_actions: [] }),
      ],
      next_cursor: null,
    })));
    renderApp("/app", { me: makeMe() });
    expect(await screen.findByRole("link", { name: "ESC-ACT" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "ESC-WAIT" })).not.toBeInTheDocument();
    expect(screen.getByText(/SIM-BANK-0001/)).toBeInTheDocument();
  });
});
