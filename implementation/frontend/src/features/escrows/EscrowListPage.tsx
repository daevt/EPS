import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import type { EscrowState, EscrowSummary } from "../../api/types";
import { secondaryButtonClass } from "../../components/Field";
import { Money } from "../../components/Money";
import { ProblemAlert } from "../../components/ProblemAlert";
import { STATE_LABEL, StateBadge } from "../../components/StateBadge";

export function EscrowTable({ items }: { items: EscrowSummary[] }) {
  return (
    <table className="mt-4 w-full border-collapse bg-white text-sm">
      <thead>
        <tr className="border-b text-left text-slate-600">
          <th className="p-2">Reference</th>
          <th className="p-2">My role</th>
          <th className="p-2">Counterparty</th>
          <th className="p-2">Type</th>
          <th className="p-2 text-right">Amount</th>
          <th className="p-2">State</th>
        </tr>
      </thead>
      <tbody>
        {items.map((e) => (
          <tr key={e.id} className="border-b">
            <td className="p-2">
              <Link to={`/app/escrows/${e.id}`} className="text-indigo-700 underline">
                {e.reference}
              </Link>
            </td>
            <td className="p-2">{e.my_role === "BUYER" ? "Buyer" : "Seller"}</td>
            <td className="p-2">{e.counterparty.display_name}</td>
            <td className="p-2">{e.transaction_type === "GOODS" ? "Goods" : "Services"}</td>
            <td className="p-2 text-right">
              <Money amount={e.amount_vnd} />
            </td>
            <td className="p-2">
              <StateBadge state={e.state} />
              {e.has_open_dispute && <span className="ml-2 text-xs text-red-700">Dispute open</span>}
              {e.has_pending_refund_proposal && (
                <span className="ml-2 text-xs text-amber-800">Refund proposed</span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** U4: /app/buying (role=BUYER) and /app/selling (role=SELLER), filterable, cursor-paged. */
export function EscrowListPage({ role }: { role: "BUYER" | "SELLER" }) {
  const [state, setState] = useState<EscrowState | "">("");
  const query = useInfiniteQuery({
    queryKey: keys.escrows({ role, state }),
    queryFn: ({ pageParam }) =>
      api.listEscrows({ role, state: state || undefined, cursor: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const items = query.data?.pages.flatMap((p) => p.items) ?? [];
  const title = role === "BUYER" ? "Buying" : "Selling";
  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h1 className="text-2xl font-semibold">{title}</h1>
        <label className="text-sm">
          State{" "}
          <select
            className="rounded border border-slate-300 px-2 py-1"
            value={state}
            onChange={(e) => setState(e.target.value as EscrowState | "")}
          >
            <option value="">All states</option>
            {Object.entries(STATE_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <ProblemAlert error={query.error as ApiError | null} />
      {query.isPending && <p className="mt-4 text-slate-600">Loading…</p>}
      {!query.isPending && items.length === 0 && !query.error && (
        <p className="mt-4 text-slate-600">
          No escrows {role === "BUYER" ? "where you are the Buyer" : "where you are the Seller"}
          {state ? " in this state" : ""} yet.
          {role === "BUYER" && (
            <>
              {" "}
              <Link to="/app/escrows/new" className="underline">
                Create one
              </Link>
              .
            </>
          )}
        </p>
      )}
      {items.length > 0 && <EscrowTable items={items} />}
      {query.hasNextPage && (
        <button
          type="button"
          className={`${secondaryButtonClass} mt-4`}
          onClick={() => query.fetchNextPage()}
          disabled={query.isFetchingNextPage}
        >
          Load more
        </button>
      )}
    </section>
  );
}
