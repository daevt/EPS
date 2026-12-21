import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import { Field, buttonClass, inputClass } from "../../components/Field";
import { Money } from "../../components/Money";
import { ProblemAlert } from "../../components/ProblemAlert";
import { STATE_LABEL } from "../../components/StateBadge";

function isoDay(d: Date): string {
  return d.toISOString().slice(0, 10);
}

/** A3: counts and simulated VND totals per state; pending kept apart from final outcomes. */
export function AnalyticsPage() {
  const today = new Date();
  const [from, setFrom] = useState(isoDay(new Date(today.getTime() - 30 * 86_400_000)));
  const [to, setTo] = useState(isoDay(new Date(today.getTime() + 86_400_000)));
  const [type, setType] = useState("");
  const [filters, setFilters] = useState({ from, to, type });
  const query = useQuery({
    queryKey: keys.admin.analytics(filters),
    queryFn: () =>
      api.analytics({
        from: `${filters.from}T00:00:00Z`,
        to: `${filters.to}T00:00:00Z`,
        transaction_type: filters.type || undefined,
      }),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setFilters({ from, to, type });
  };
  const a = query.data;
  return (
    <section>
      <h1 className="text-2xl font-semibold">Analytics</h1>
      <form onSubmit={submit} className="mt-4 flex flex-wrap items-end gap-4">
        <Field label="From (created on or after)">
          {(p) => <input {...p} type="date" className={inputClass} value={from} onChange={(e) => setFrom(e.target.value)} />}
        </Field>
        <Field label="To (created before)">
          {(p) => <input {...p} type="date" className={inputClass} value={to} onChange={(e) => setTo(e.target.value)} />}
        </Field>
        <Field label="Transaction type">
          {(p) => (
            <select {...p} className={inputClass} value={type} onChange={(e) => setType(e.target.value)}>
              <option value="">All</option>
              <option value="GOODS">Goods</option>
              <option value="SERVICES">Services</option>
            </select>
          )}
        </Field>
        <button type="submit" className={`${buttonClass} mb-4`}>Apply</button>
      </form>
      <ProblemAlert error={query.error as ApiError | null} />
      {a && (
        <>
          <p className="text-sm text-slate-600">
            <strong className="rounded bg-amber-100 px-1 text-amber-900">Simulated data</strong> · observed{" "}
            {new Date(a.observed_at).toLocaleString()}
          </p>
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded border bg-white p-3" data-testid="held">
              <p className="text-xs text-slate-600">Held (incl. pending payouts)</p>
              <p className="text-lg font-semibold"><Money amount={a.held_amount_vnd} /></p>
            </div>
            <div className="rounded border bg-white p-3" data-testid="pending-funding">
              <p className="text-xs text-slate-600">Funding awaiting confirmation (not held)</p>
              <p className="text-lg font-semibold"><Money amount={a.pending_funding_amount_vnd} /></p>
            </div>
            <div className="rounded border bg-white p-3" data-testid="released">
              <p className="text-xs text-slate-600">Released (final)</p>
              <p className="text-lg font-semibold"><Money amount={a.released_amount_vnd} /></p>
            </div>
            <div className="rounded border bg-white p-3" data-testid="refunded">
              <p className="text-xs text-slate-600">Refunded (final)</p>
              <p className="text-lg font-semibold"><Money amount={a.refunded_amount_vnd} /></p>
            </div>
          </div>
          <table className="mt-6 w-full bg-white text-sm">
            <thead>
              <tr className="border-b text-left text-slate-600">
                <th className="p-2">State</th><th className="p-2 text-right">Escrows</th><th className="p-2 text-right">Amount</th>
              </tr>
            </thead>
            <tbody>
              {a.by_state.map((row) => (
                <tr key={row.state} className="border-b">
                  <td className="p-2">{STATE_LABEL[row.state]}</td>
                  <td className="p-2 text-right">{row.count}</td>
                  <td className="p-2 text-right"><Money amount={row.amount_vnd} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}
