import { useInfiniteQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import { Field, buttonClass, inputClass, secondaryButtonClass } from "../../components/Field";
import { ProblemAlert } from "../../components/ProblemAlert";

/** A4: read-only, filterable audit trail. There are deliberately no edit/delete controls. */
export function AuditPage() {
  const [form, setForm] = useState({ escrow_reference: "", event_type: "", from: "", to: "" });
  const [filters, setFilters] = useState(form);
  const query = useInfiniteQuery({
    queryKey: keys.admin.audit(filters),
    queryFn: ({ pageParam }) =>
      api.auditEvents({
        escrow_reference: filters.escrow_reference.trim() || undefined,
        event_type: filters.event_type.trim() || undefined,
        from: filters.from ? `${filters.from}T00:00:00Z` : undefined,
        to: filters.to ? `${filters.to}T00:00:00Z` : undefined,
        cursor: pageParam,
      }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const items = query.data?.pages.flatMap((p) => p.items) ?? [];
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setFilters(form);
  };
  return (
    <section>
      <h1 className="text-2xl font-semibold">Audit trail</h1>
      <p className="text-sm text-slate-600">Read-only. Personal data is masked; secrets are never recorded.</p>
      <form onSubmit={submit} className="mt-4 flex flex-wrap items-end gap-4">
        <Field label="Escrow reference">{(p) => <input {...p} className={inputClass} value={form.escrow_reference} onChange={set("escrow_reference")} />}</Field>
        <Field label="Event type">{(p) => <input {...p} className={inputClass} value={form.event_type} onChange={set("event_type")} />}</Field>
        <Field label="From">{(p) => <input {...p} type="date" className={inputClass} value={form.from} onChange={set("from")} />}</Field>
        <Field label="To">{(p) => <input {...p} type="date" className={inputClass} value={form.to} onChange={set("to")} />}</Field>
        <button type="submit" className={`${buttonClass} mb-4`}>Filter</button>
      </form>
      <ProblemAlert error={query.error as ApiError | null} />
      {query.isSuccess && items.length === 0 && <p className="text-slate-600">No matching events.</p>}
      {items.length > 0 && (
        <table className="w-full bg-white text-sm">
          <thead>
            <tr className="border-b text-left text-slate-600">
              <th className="p-2">#</th><th className="p-2">Time</th><th className="p-2">Actor</th>
              <th className="p-2">Event</th><th className="p-2">Escrow</th><th className="p-2">Change</th>
              <th className="p-2">Reason</th><th className="p-2">Correlation</th>
            </tr>
          </thead>
          <tbody>
            {items.map((ev) => (
              <tr key={ev.id} className="border-b align-top">
                <td className="p-2">{ev.id}</td>
                <td className="p-2">{new Date(ev.occurred_at).toLocaleString()}</td>
                <td className="p-2">{ev.actor_display}</td>
                <td className="p-2 font-mono text-xs">{ev.event_type}</td>
                <td className="p-2">{ev.escrow_reference ?? "—"}</td>
                <td className="p-2">{ev.previous_state || ev.new_state ? `${ev.previous_state ?? "∅"} → ${ev.new_state ?? "∅"}` : "—"}</td>
                <td className="p-2">{ev.reason ?? "—"}</td>
                <td className="p-2 font-mono text-xs">{ev.correlation_id.slice(0, 8)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {query.hasNextPage && (
        <button type="button" className={`${secondaryButtonClass} mt-4`} onClick={() => query.fetchNextPage()}>
          Load more
        </button>
      )}
    </section>
  );
}
