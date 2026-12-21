import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import type { EscrowDetail } from "../../api/types";
import { Money } from "../../components/Money";
import { PaymentStatus } from "../../components/PaymentStatus";
import { ProblemAlert } from "../../components/ProblemAlert";
import { StateBadge } from "../../components/StateBadge";
import { ActionPanel } from "./ActionPanel";

export const PENDING_POLL_MS = 3_000;

function when(value: string | null | undefined): string {
  return value ? new Date(value).toLocaleString() : "—";
}

const PROPOSAL_STATUS: Record<string, string> = {
  PENDING: "Pending",
  WITHDRAWN: "Withdrawn",
  REJECTED: "Rejected",
  APPROVED: "Accepted",
  INVALIDATED: "Cancelled by a dispute",
};

/** U4 detail: terms, policy snapshot, key dates, payment status and the action hub. */
export function EscrowDetailPage() {
  const { id = "" } = useParams();
  const query = useQuery({
    queryKey: keys.escrow(id),
    queryFn: () => api.escrow(id),
    // Poll while a provider result is outstanding; stop once it is final.
    refetchInterval: (q) => (q.state.data?.payment_status.is_pending ? PENDING_POLL_MS : false),
  });
  if (query.isPending) return <p className="text-slate-600">Loading…</p>;
  if (query.error) return <ProblemAlert error={query.error as ApiError} />;
  const e: EscrowDetail = query.data;
  return (
    <article>
      <header className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">Escrow {e.reference}</h1>
        <StateBadge state={e.state} />
        <span className="text-sm text-slate-600">
          You are the {e.my_role === "BUYER" ? "Buyer" : "Seller"}
        </span>
      </header>
      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <section className="rounded border bg-white p-4">
            <h2 className="text-lg font-semibold">Terms</h2>
            <dl className="mt-2 grid grid-cols-3 gap-y-2 text-sm">
              <dt className="text-slate-600">Amount</dt>
              <dd className="col-span-2"><Money amount={e.amount_vnd} /></dd>
              <dt className="text-slate-600">Type</dt>
              <dd className="col-span-2">{e.transaction_type === "GOODS" ? "Goods" : "Services"}</dd>
              <dt className="text-slate-600">Buyer</dt>
              <dd className="col-span-2">{e.buyer.display_name}</dd>
              <dt className="text-slate-600">Seller</dt>
              <dd className="col-span-2">{e.seller.display_name}</dd>
              <dt className="text-slate-600">Deliverable</dt>
              <dd className="col-span-2 whitespace-pre-wrap">{e.deliverable_description}</dd>
              <dt className="text-slate-600">Acceptance criteria</dt>
              <dd className="col-span-2 whitespace-pre-wrap">{e.acceptance_criteria}</dd>
              <dt className="text-slate-600">Evidence policy</dt>
              <dd className="col-span-2">
                {e.policy_snapshot
                  ? `Version ${e.policy_snapshot.version}: delivery evidence ${e.policy_snapshot.evidence_required ? "required" : "optional"}`
                  : "—"}
              </dd>
            </dl>
          </section>
          <section className="rounded border bg-white p-4">
            <h2 className="text-lg font-semibold">Payment</h2>
            <div className="mt-2"><PaymentStatus status={e.payment_status} /></div>
          </section>
          {e.delivery && (
            <section className="rounded border bg-white p-4">
              <h2 className="text-lg font-semibold">Delivery</h2>
              <p className="mt-1 whitespace-pre-wrap text-sm">{e.delivery.description}</p>
              {e.delivery.files.length > 0 && (
                <ul className="mt-2 text-sm">
                  {e.delivery.files.map((f) => (
                    <li key={f.id}><a className="text-indigo-700 underline" href={f.download_url}>{f.filename}</a></li>
                  ))}
                </ul>
              )}
            </section>
          )}
          {e.refund_proposal && (
            <section className="rounded border bg-white p-4 text-sm">
              <h2 className="text-lg font-semibold">Refund proposal</h2>
              <p className="mt-1">
                {e.refund_proposal.proposer_role === "BUYER" ? "Buyer" : "Seller"}: “{e.refund_proposal.reason}” —{" "}
                {PROPOSAL_STATUS[e.refund_proposal.status]}
              </p>
            </section>
          )}
          {e.dispute && (
            <section className="rounded border bg-white p-4 text-sm">
              <h2 className="text-lg font-semibold">Dispute</h2>
              <p className="mt-1">
                {e.dispute.status === "OPEN" ? "Open — awaiting an Admin decision." : "Resolved by an Admin."}{" "}
                <Link to={`/app/escrows/${e.id}/dispute`} className="text-indigo-700 underline">View dispute</Link>
              </p>
            </section>
          )}
          <section className="rounded border bg-white p-4 text-sm">
            <h2 className="text-lg font-semibold">Key dates</h2>
            <ul className="mt-1 space-y-1">
              <li>Terms locked: {when(e.terms_locked_at)}</li>
              <li>Delivery recorded: {when(e.delivery?.recorded_at)}</li>
              <li>Last change: {when(e.updated_at)}</li>
            </ul>
          </section>
        </div>
        <ActionPanel escrow={e} />
      </div>
    </article>
  );
}
