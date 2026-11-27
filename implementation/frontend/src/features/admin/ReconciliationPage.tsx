import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { type ApiError, useIdempotentMutation } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import type { PaymentAttempt, ReconciliationResult } from "../../api/types";
import { Field, inputClass, secondaryButtonClass, buttonClass } from "../../components/Field";
import { Money } from "../../components/Money";
import { ProblemAlert } from "../../components/ProblemAlert";

const OUTCOME_TEXT: Record<string, string> = {
  APPLIED: "Provider result applied.",
  DUPLICATE: "Already final — nothing to reconcile.",
  NON_FINAL: "Still unresolved at the provider. Nothing changed.",
  UNAVAILABLE: "The provider could not be reached. Nothing changed.",
  MISMATCH: "The provider's answer did not match this attempt. It was flagged; nothing changed.",
  CONTRADICTION: "The provider contradicted a final result. It was flagged; nothing changed.",
  STALE_IGNORED: "An outdated provider answer was ignored.",
};

function AttemptRow({ attempt }: { attempt: PaymentAttempt }) {
  const qc = useQueryClient();
  const [result, setResult] = useState<ReconciliationResult | null>(null);
  const [retrying, setRetrying] = useState(false);
  const [reason, setReason] = useState("");
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["admin", "attempts"] });
    qc.invalidateQueries({ queryKey: ["admin", "flags"] });
  };
  const query = useIdempotentMutation<ReconciliationResult, void>((_, key) => api.queryAttempt(attempt.id, key), {
    onSuccess: (r) => {
      setResult(r);
      refresh();
    },
  });
  const retry = useIdempotentMutation<PaymentAttempt, string>((why, key) => api.retryAttempt(attempt.id, why, key), {
    onSuccess: () => {
      setRetrying(false);
      setResult(null);
      refresh();
    },
  });
  return (
    <tr className="border-b align-top">
      <td className="p-2 font-mono text-xs">{attempt.reference}</td>
      <td className="p-2">{attempt.escrow_reference}</td>
      <td className="p-2">{attempt.kind} · {attempt.provider}</td>
      <td className="p-2 text-right"><Money amount={attempt.amount_vnd} /></td>
      <td className="p-2">{attempt.status}{attempt.retry_of ? " (retry)" : ""}</td>
      <td className="p-2">
        <ProblemAlert error={query.error ?? retry.error} />
        <button type="button" className={secondaryButtonClass} disabled={query.isPending} onClick={() => query.mutate()}>
          Query provider
        </button>
        {result && (
          <p role="status" className="mt-2 text-xs">
            {OUTCOME_TEXT[result.outcome] ?? result.outcome} Escrow is now {result.escrow_state}.
          </p>
        )}
        {result?.retry_allowed && !retrying && (
          <button type="button" className={`${buttonClass} mt-2`} onClick={() => setRetrying(true)}>
            Retry payout…
          </button>
        )}
        {retrying && (
          <form className="mt-2" onSubmit={(e) => {
            e.preventDefault();
            retry.mutate(reason);
          }}>
            <Field label="Reason for the retry">
              {(p) => <textarea {...p} rows={2} className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)} />}
            </Field>
            <button type="submit" className={buttonClass} disabled={!reason.trim() || retry.isPending}>
              Retry same payout
            </button>
          </form>
        )}
      </td>
    </tr>
  );
}

/**
 * A5. Admins can only (a) ask the original provider for the result and (b) retry a payout
 * the provider confirmed FAILED, with a reason. There is no "mark successful" control.
 */
export function ReconciliationPage() {
  const [status, setStatus] = useState("");
  const attempts = useQuery({ queryKey: keys.admin.attempts(status || undefined), queryFn: () => api.attempts(status || undefined) });
  const flags = useQuery({ queryKey: keys.admin.flags(), queryFn: () => api.flags() });
  return (
    <section>
      <h1 className="text-2xl font-semibold">Reconciliation</h1>
      <label className="mt-4 block text-sm">
        Show{" "}
        <select className="rounded border px-2 py-1" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Needs attention (pending, unknown, failed payouts)</option>
          <option value="PENDING">Pending</option>
          <option value="UNKNOWN">Unknown</option>
          <option value="FAILED">Failed</option>
          <option value="SUCCEEDED">Succeeded</option>
        </select>
      </label>
      <ProblemAlert error={(attempts.error ?? flags.error) as ApiError | null} />
      {attempts.data?.length === 0 && <p className="mt-4 text-slate-600">No payment attempts to show.</p>}
      {attempts.data && attempts.data.length > 0 && (
        <table className="mt-4 w-full bg-white text-sm">
          <thead>
            <tr className="border-b text-left text-slate-600">
              <th className="p-2">Reference</th><th className="p-2">Escrow</th><th className="p-2">Kind</th>
              <th className="p-2 text-right">Amount</th><th className="p-2">Status</th><th className="p-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            {attempts.data.map((a) => <AttemptRow key={a.id} attempt={a} />)}
          </tbody>
        </table>
      )}
      <h2 className="mt-8 text-lg font-semibold">Reconciliation flags (read-only)</h2>
      <p className="text-sm text-slate-600">Flags close only when a matching provider result arrives.</p>
      {flags.data?.length === 0 && <p className="mt-2 text-slate-600">No flags.</p>}
      <ul className="mt-2 space-y-1 text-sm">
        {flags.data?.map((f) => (
          <li key={f.id} className="rounded border bg-white p-2">
            {f.reason} · {f.provider} · {f.attempt_reference ?? "unknown reference"} · {f.status} · seen{" "}
            {f.occurrence_count}×
          </li>
        ))}
      </ul>
    </section>
  );
}
