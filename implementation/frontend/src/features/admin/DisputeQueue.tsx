import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import { ProblemAlert } from "../../components/ProblemAlert";

/** A1 worklist. */
export function DisputeQueue() {
  const [status, setStatus] = useState<"OPEN" | "RESOLVED" | "">("OPEN");
  const query = useQuery({
    queryKey: keys.admin.disputes(status || undefined),
    queryFn: () => api.adminDisputes(status || undefined),
  });
  return (
    <section>
      <div className="flex items-end justify-between">
        <h1 className="text-2xl font-semibold">Disputes</h1>
        <label className="text-sm">
          Status{" "}
          <select className="rounded border px-2 py-1" value={status}
            onChange={(e) => setStatus(e.target.value as typeof status)}>
            <option value="OPEN">Open</option>
            <option value="RESOLVED">Resolved</option>
            <option value="">All</option>
          </select>
        </label>
      </div>
      <ProblemAlert error={query.error as ApiError | null} />
      {query.data?.length === 0 && <p className="mt-4 text-slate-600">No disputes.</p>}
      <ul className="mt-4 space-y-2">
        {query.data?.map((d) => (
          <li key={d.id} className="rounded border bg-white p-3 text-sm">
            <Link to={`/admin/disputes/${d.id}`} className="font-medium text-indigo-700 underline">
              Dispute opened by the {d.opener_role === "BUYER" ? "Buyer" : "Seller"}
            </Link>{" "}
            — {d.status === "OPEN" ? "Open" : "Resolved"} · evidence revision {d.evidence_revision}
            <p className="mt-1 text-slate-600">“{d.reason}”</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
