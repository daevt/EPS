import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { type ApiError, useIdempotentMutation } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import type { EscrowDetail } from "../../api/types";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Field, buttonClass, inputClass } from "../../components/Field";
import { Money } from "../../components/Money";
import { PaymentStatus } from "../../components/PaymentStatus";
import { ProblemAlert } from "../../components/ProblemAlert";
import { StateBadge } from "../../components/StateBadge";
import { EvidenceList } from "../disputes/EvidenceList";

type Outcome = "RELEASE" | "REFUND";

/**
 * A1 review and decision. The decision names the evidence revision the Admin reviewed; if
 * new evidence arrived meanwhile the server answers STALE_EVIDENCE_REVISION, the page reloads
 * and highlights the new entries. Only full RELEASE or full REFUND exist — no split option.
 */
export function DisputeReview() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const review = useQuery({ queryKey: keys.admin.dispute(id), queryFn: () => api.adminDispute(id) });
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [reason, setReason] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [staleFrom, setStaleFrom] = useState<number | undefined>(undefined);
  const decide = useIdempotentMutation<EscrowDetail, { outcome: Outcome; reason: string; revision: number }>(
    (v, key) => api.decideDispute(id, { outcome: v.outcome, reason: v.reason, reviewed_revision: v.revision }, key),
    {
      onSuccess: () => {
        setConfirming(false);
        qc.invalidateQueries({ queryKey: keys.admin.dispute(id) });
        qc.invalidateQueries({ queryKey: ["admin", "disputes"] });
      },
      onError: (error, v) => {
        setConfirming(false);
        if (error.problem.code === "STALE_EVIDENCE_REVISION") {
          setStaleFrom(v.revision);
          qc.invalidateQueries({ queryKey: keys.admin.dispute(id) });
        }
      },
    },
  );
  if (review.isPending) return <p className="text-slate-600">Loading…</p>;
  if (review.error) return <ProblemAlert error={review.error as ApiError} />;
  const { dispute, escrow, attempts } = review.data;
  const open = dispute.status === "OPEN";
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setConfirming(true);
  };
  return (
    <article>
      <Link to="/admin/disputes" className="text-sm underline">← Disputes</Link>
      <h1 className="mt-2 text-2xl font-semibold">Dispute on escrow {escrow.reference}</h1>
      <div className="mt-4 grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <section className="rounded border bg-white p-4 text-sm">
            <h2 className="text-lg font-semibold">Agreement</h2>
            <p className="mt-1">
              <Money amount={escrow.amount_vnd} /> · {escrow.transaction_type} · <StateBadge state={escrow.state} />
            </p>
            <p className="mt-1">Buyer: {escrow.buyer.display_name} · Seller: {escrow.seller.display_name}</p>
            <p className="mt-2 whitespace-pre-wrap"><strong>Deliverable:</strong> {escrow.deliverable_description}</p>
            <p className="mt-1 whitespace-pre-wrap"><strong>Acceptance criteria:</strong> {escrow.acceptance_criteria}</p>
          </section>
          <section className="rounded border bg-white p-4 text-sm">
            <h2 className="text-lg font-semibold">Delivery record</h2>
            {escrow.delivery ? (
              <>
                <p className="mt-1 whitespace-pre-wrap">{escrow.delivery.description}</p>
                <ul className="mt-1">
                  {escrow.delivery.files.map((f) => (
                    <li key={f.id}><a className="text-indigo-700 underline" href={f.download_url}>{f.filename}</a></li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="mt-1 text-slate-600">No delivery was recorded.</p>
            )}
          </section>
          <section>
            <h2 className="text-lg font-semibold">
              Evidence (current revision {dispute.evidence_revision})
            </h2>
            <p className="mb-2 text-sm text-slate-600">
              Opened by the {dispute.opener_role === "BUYER" ? "Buyer" : "Seller"}: “{dispute.reason}”
            </p>
            <EvidenceList evidence={dispute.evidence} highlightFrom={staleFrom} />
          </section>
        </div>
        <aside className="space-y-6">
          <section className="rounded border bg-white p-4">
            <h2 className="text-lg font-semibold">Payment status</h2>
            <PaymentStatus status={escrow.payment_status} />
            <p className="mt-2 text-xs text-slate-500">{attempts.length} payment attempt(s) recorded.</p>
          </section>
          <section className="rounded border bg-white p-4">
            <h2 className="text-lg font-semibold">Decision</h2>
            {dispute.decision ? (
              <div className="mt-2 text-sm">
                <p>Full {dispute.decision.outcome === "RELEASE" ? "release to the Seller" : "refund to the original source"}</p>
                <p className="mt-1">Reason: {dispute.decision.reason}</p>
              </div>
            ) : open ? (
              <form onSubmit={submit} className="mt-2">
                {staleFrom !== undefined && (
                  <p role="status" className="mb-2 rounded bg-amber-50 p-2 text-sm text-amber-900">
                    New evidence arrived after revision {staleFrom}. Review the highlighted entries,
                    then decide again.
                  </p>
                )}
                <ProblemAlert error={decide.error?.problem.code === "STALE_EVIDENCE_REVISION" ? null : decide.error} />
                <fieldset className="mb-3">
                  <legend className="mb-1 text-sm font-medium">Outcome</legend>
                  <label className="block text-sm">
                    <input type="radio" name="outcome" checked={outcome === "RELEASE"} onChange={() => setOutcome("RELEASE")} />{" "}
                    Full release to the Seller
                  </label>
                  <label className="block text-sm">
                    <input type="radio" name="outcome" checked={outcome === "REFUND"} onChange={() => setOutcome("REFUND")} />{" "}
                    Full refund to the Buyer's original source
                  </label>
                </fieldset>
                <Field label="Reason (recorded and shown to both parties)">
                  {(p) => <textarea {...p} rows={3} maxLength={2000} className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)} />}
                </Field>
                <button type="submit" className={buttonClass} disabled={!outcome || !reason.trim() || decide.isPending}>
                  Decide (reviewed revision {dispute.evidence_revision})
                </button>
              </form>
            ) : null}
          </section>
        </aside>
      </div>
      <ConfirmDialog
        open={confirming}
        title="Record this final decision?"
        confirmLabel="Record decision"
        busy={decide.isPending}
        onCancel={() => setConfirming(false)}
        onConfirm={() => outcome && decide.mutate({ outcome, reason, revision: dispute.evidence_revision })}
      >
        Full {outcome === "RELEASE" ? "release to the Seller" : "refund to the Buyer"} of{" "}
        <Money amount={escrow.amount_vnd} />. The decision is final and the payout direction
        cannot be changed afterwards.
      </ConfirmDialog>
    </article>
  );
}
