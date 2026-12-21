/** T147 — A2 UI: only the two flags are editable; publish with reason; stale handling. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { PolicyVersion } from "../../api/types";
import { makeMe, problem } from "../../test/fixtures";
import { API, capture, type Captured, renderApp } from "../../test/render";
import { server } from "../../test/server";

const V1: PolicyVersion = { version: 1, goods_evidence_required: false, services_evidence_required: true,
  change_reason: "Initial policy", created_at: "2026-11-01T00:00:00Z" };

describe("policy page", () => {
  it("edits only the two flags and publishes against the shown version", async () => {
    const calls: Captured[] = [];
    let current = V1;
    server.use(
      http.get(`${API}/admin/policy`, () => HttpResponse.json(current)),
      http.get(`${API}/admin/policy/versions`, () => HttpResponse.json([current])),
      http.post(`${API}/admin/policy/versions`, async ({ request }) => {
        calls.push(await capture(request));
        current = { ...V1, version: 2, goods_evidence_required: true, change_reason: "Photos" };
        return HttpResponse.json(current, { status: 201 });
      }),
    );
    renderApp("/admin/policy", { me: makeMe("ADMIN", ["POLICY_MANAGE"]) });
    const user = userEvent.setup();
    const form = (await screen.findByText(/Editing version 1/)).closest("form")!;
    const boxes = within(form).getAllByRole("checkbox");
    expect(boxes).toHaveLength(2);
    expect(within(form).getAllByRole("textbox")).toHaveLength(1); // the reason only
    await user.click(within(form).getByLabelText(/GOODS/));
    await user.type(within(form).getByLabelText("Reason for the change"), "Photos");
    await user.click(within(form).getByRole("button", { name: "Publish" }));
    expect(await screen.findByText(/Version 2 published/)).toBeInTheDocument();
    expect(calls[0]!.body).toEqual({ base_version: 1, goods_evidence_required: true,
      services_evidence_required: true, change_reason: "Photos" });
  });

  it("stale version: shows the problem and reloads the current policy", async () => {
    let gets = 0;
    server.use(
      http.get(`${API}/admin/policy`, () => {
        gets += 1;
        return HttpResponse.json(gets === 1 ? V1 : { ...V1, version: 3 });
      }),
      http.get(`${API}/admin/policy/versions`, () => HttpResponse.json([V1])),
      http.post(`${API}/admin/policy/versions`, () =>
        HttpResponse.json(problem(409, "STALE_POLICY_VERSION"), { status: 409 })),
    );
    renderApp("/admin/policy", { me: makeMe("ADMIN", ["POLICY_MANAGE"]) });
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Reason for the change"), "x");
    await user.click(screen.getByRole("button", { name: "Publish" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Another Admin changed the policy");
    expect(await screen.findByText(/Editing version 3/)).toBeInTheDocument();
  });
});
