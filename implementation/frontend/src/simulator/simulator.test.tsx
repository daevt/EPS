/** T151 — Simulated Provider Console: separate bundle, talks only to /mock-api, one button
 * per provider-side outcome, dispatch-mode toggle. */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "../test/server";
import type { Instruction } from "./mockClient";
import { SimulatorPage } from "./SimulatorPage";

const MOCK = "*/mock-api/control";

function instruction(overrides: Partial<Instruction> = {}): Instruction {
  return { id: "i1", provider: "BANK", eps_reference: "PAY-ABC123", provider_ref: "BANK-1",
    kind: "FUNDING", amount_vnd: 2_500_000, currency: "VND", counterparty_ref: "SIM-BANK-0001",
    status: "PENDING", has_held_callback: false, created_at: "2026-11-25T09:00:00Z", ...overrides };
}

describe("Simulator console", () => {
  it("shows the not-part-of-EPS banner, modes and instructions; actions hit the mock API", async () => {
    let mode = "NORMAL";
    let current = instruction();
    const posts: string[] = [];
    server.use(
      http.get(`${MOCK}/providers`, () => HttpResponse.json([
        { provider: "BANK", dispatch_mode: mode }, { provider: "GATEWAY", dispatch_mode: "NORMAL" }])),
      http.put(`${MOCK}/providers/bank/dispatch-mode`, async ({ request }) => {
        mode = ((await request.json()) as { mode: string }).mode;
        return HttpResponse.json({ provider: "BANK", dispatch_mode: mode });
      }),
      http.get(`${MOCK}/instructions`, () => HttpResponse.json([current])),
      http.post(`${MOCK}/instructions/i1/:action`, ({ params, request }) => {
        posts.push(`${String(params.action)}${new URL(request.url).search}`);
        current = instruction({ status: "SUCCEEDED" });
        return HttpResponse.json({ instruction: current, callback: { status_code: 200, response: { outcome: "APPLIED" } } });
      }),
    );
    render(<SimulatorPage />);
    expect(screen.getByRole("note")).toHaveTextContent("Simulated Provider Console — not part of EPS");
    const card = await screen.findByTestId("instruction-PAY-ABC123");
    const labels = within(card).getAllByRole("button").map((b) => b.textContent);
    expect(labels).toEqual(["Succeed", "Succeed (hold callback)", "Fail (no money moved)", "Fail (hold callback)",
      "Keep pending", "Resend (duplicate)", "Resend with new id", "Send mismatch", "Send contradiction"]);

    const user = userEvent.setup();
    await user.click(within(card).getByRole("button", { name: "Succeed (hold callback)" }));
    expect(await screen.findByText(/PAY-ABC123: Succeed \(hold callback\) → EPS answered APPLIED/)).toBeInTheDocument();
    expect(posts).toEqual(["succeed?hold=true"]);
    // once final, only replay/variant buttons remain (no second outcome)
    await screen.findByText("SUCCEEDED");
    expect(within(screen.getByTestId("instruction-PAY-ABC123")).queryByRole("button", { name: "Succeed" })).toBeNull();

    await user.click(screen.getByLabelText(/Bank: never answer dispatch/));
    expect(mode).toBe("TIMEOUT");
    expect(await screen.findByLabelText(/Bank: never answer dispatch/)).toBeChecked();
  });

  it("deliver-held appears only when a callback is held", async () => {
    server.use(
      http.get(`${MOCK}/providers`, () => HttpResponse.json([])),
      http.get(`${MOCK}/instructions`, () => HttpResponse.json([instruction({ status: "SUCCEEDED", has_held_callback: true })])),
    );
    render(<SimulatorPage />);
    const card = await screen.findByTestId("instruction-PAY-ABC123");
    expect(within(card).getByRole("button", { name: "Deliver held callback" })).toBeInTheDocument();
    expect(card).toHaveTextContent("(callback held)");
  });

  it("reports an unreachable mock service", async () => {
    server.use(http.get(`${MOCK}/providers`, () => HttpResponse.error()), http.get(`${MOCK}/instructions`, () => HttpResponse.error()));
    render(<SimulatorPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("not reachable");
  });

  it("the simulator bundle imports nothing from the EPS app", () => {
    const dir = join(__dirname);
    const offenders = readdirSync(dir)
      .filter((f) => /\.tsx?$/.test(f) && !f.endsWith(".test.tsx"))
      .flatMap((f) => {
        const text = readFileSync(join(dir, f), "utf8");
        return [...text.matchAll(/from\s+["'](\.\.\/[^"']+)["']/g)]
          .map((m) => m[1]!)
          .filter((p) => p !== "../index.css")
          .map((p) => `${f} -> ${p}`);
      });
    expect(offenders).toEqual([]);
  });
});
