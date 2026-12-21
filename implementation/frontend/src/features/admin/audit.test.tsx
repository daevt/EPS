/** T149 — A4 UI: filters, cursor paging, read-only table (no edit/delete controls). */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { AuditEvent } from "../../api/types";
import { makeMe } from "../../test/fixtures";
import { API, renderApp } from "../../test/render";
import { server } from "../../test/server";

function ev(id: number): AuditEvent {
  return { id, occurred_at: "2026-11-25T09:00:00Z", actor_type: "USER", actor_display: "USER:b***@demo.local",
    event_type: "ESCROW_CREATED", escrow_reference: "ESC-0001", entity_type: "escrow", previous_state: null,
    new_state: "AWAITING_SELLER", reason: null, correlation_id: "abcdef123456", details: {} };
}

describe("audit page", () => {
  it("filters, pages with the cursor and offers no edit/delete", async () => {
    const seen: URLSearchParams[] = [];
    server.use(http.get(`${API}/admin/audit-events`, ({ request }) => {
      const p = new URL(request.url).searchParams;
      seen.push(p);
      return p.get("cursor")
        ? HttpResponse.json({ items: [ev(2)], next_cursor: null })
        : HttpResponse.json({ items: [ev(1)], next_cursor: "1" });
    }));
    renderApp("/admin/audit", { me: makeMe("ADMIN", ["AUDIT_VIEW"]) });
    expect(await screen.findByText("USER:b***@demo.local")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByRole("cell", { name: "2" })).toBeInTheDocument();
    expect(seen[1]!.get("cursor")).toBe("1");
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Escrow reference"), "ESC-0001");
    await user.click(screen.getByRole("button", { name: "Filter" }));
    await screen.findByText("USER:b***@demo.local");
    expect(seen.at(-1)?.get("escrow_reference")).toBe("ESC-0001");
    const labels = screen.getAllByRole("button").map((b) => b.textContent ?? "");
    expect(labels.filter((l) => /edit|delete|remove/i.test(l))).toEqual([]);
  });

  it("empty result", async () => {
    server.use(http.get(`${API}/admin/audit-events`, () => HttpResponse.json({ items: [], next_cursor: null })));
    renderApp("/admin/audit", { me: makeMe("ADMIN", ["AUDIT_VIEW"]) });
    expect(await screen.findByText("No matching events.")).toBeInTheDocument();
  });
});
