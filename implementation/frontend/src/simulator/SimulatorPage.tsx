import { useCallback, useEffect, useState } from "react";
import { ACTIONS, type Instruction, type MockProvider, type ProviderMode, mock } from "./mockClient";

const POLL_MS = 3_000;
const vnd = new Intl.NumberFormat("vi-VN", { style: "currency", currency: "VND" });

/**
 * Simulated Provider Console (FR-031): lets a tester decide what the simulated Bank and
 * Gateway do with each instruction EPS sent. It is NOT part of EPS and has no EPS login.
 */
export function SimulatorPage() {
  const [modes, setModes] = useState<ProviderMode[]>([]);
  const [instructions, setInstructions] = useState<Instruction[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [log, setLog] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [m, i] = await Promise.all([mock.providers(), mock.instructions()]);
      setModes(m);
      setInstructions(i);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  const toggle = async (provider: MockProvider, timeout: boolean) => {
    try {
      await mock.setMode(provider, timeout ? "TIMEOUT" : "NORMAL");
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const act = async (ins: Instruction, path: string, label: string) => {
    setBusy(true);
    try {
      const r = await mock.act(ins.id, path);
      const outcome = r.held ? "callback held" : r.callback?.response?.outcome ?? `HTTP ${r.callback?.status_code ?? "?"}`;
      setLog((l) => [`${ins.eps_reference}: ${label} → EPS answered ${outcome}`, ...l].slice(0, 20));
      await load();
    } catch (e) {
      setLog((l) => [`${ins.eps_reference}: ${label} → ${(e as Error).message}`, ...l].slice(0, 20));
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="mx-auto max-w-6xl p-6">
      <p role="note" className="rounded bg-red-100 px-3 py-2 text-sm text-red-900">
        Simulated Provider Console — not part of EPS. It controls the fake Bank and Gateway only.
      </p>
      <h1 className="mt-4 text-2xl font-semibold">Simulated providers</h1>
      {error && <p role="alert" className="mt-2 rounded bg-red-50 p-2 text-sm text-red-800">{error}</p>}

      <section className="mt-4 flex flex-wrap gap-6">
        {modes.map((m) => (
          <label key={m.provider} className="text-sm">
            <input type="checkbox" checked={m.dispatch_mode === "TIMEOUT"}
              onChange={(e) => void toggle(m.provider, e.target.checked)} />{" "}
            {m.provider === "BANK" ? "Bank" : "Gateway"}: never answer dispatch (timeout)
          </label>
        ))}
      </section>

      <h2 className="mt-6 text-lg font-semibold">Instructions received</h2>
      {instructions.length === 0 && <p className="text-sm text-slate-600">No instructions yet.</p>}
      <ul className="mt-2 space-y-3">
        {instructions.map((ins) => (
          <li key={ins.id} className="rounded border bg-white p-3 text-sm" data-testid={`instruction-${ins.eps_reference}`}>
            <p>
              <strong>{ins.provider}</strong> · {ins.kind} · {vnd.format(ins.amount_vnd)} ·{" "}
              <span className="font-mono">{ins.eps_reference}</span> · status <strong>{ins.status}</strong>
              {ins.has_held_callback && <span className="ml-2 text-amber-800">(callback held)</span>}
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              {ACTIONS.filter((a) =>
                ("pendingOnly" in a && a.pendingOnly ? ins.status === "PENDING" : true) &&
                ("heldOnly" in a && a.heldOnly ? ins.has_held_callback : true),
              ).map((a) => (
                <button key={a.id} type="button" disabled={busy}
                  className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-50 disabled:opacity-50"
                  onClick={() => void act(ins, a.path, a.label)}>
                  {a.label}
                </button>
              ))}
            </div>
          </li>
        ))}
      </ul>

      <h2 className="mt-6 text-lg font-semibold">Activity</h2>
      <ul className="mt-1 text-xs text-slate-700" aria-live="polite">
        {log.map((line, i) => <li key={`${i}-${line}`}>{line}</li>)}
      </ul>
    </main>
  );
}
