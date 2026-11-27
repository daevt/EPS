import { useState } from "react";
import { api } from "../../api/endpoints";
import type { EscrowDetail } from "../../api/types";
import { Field, buttonClass, dangerButtonClass, inputClass, secondaryButtonClass } from "../../components/Field";
import { ProblemAlert } from "../../components/ProblemAlert";
import { useEscrowAction } from "../escrows/useEscrowAction";

/**
 * U7/U8. Every button is gated by allowed_actions: the proposer gets WITHDRAW_REFUND, only the
 * counterpart gets RESPOND_REFUND — so a self-approval button can never render.
 */
export function RefundPanel({ escrow }: { escrow: EscrowDetail }) {
  const actions = escrow.allowed_actions;
  const proposal = escrow.refund_proposal;
  const [reason, setReason] = useState("");
  const propose = useEscrowAction(escrow.id, (r: string, key) => api.proposeRefund(escrow.id, r, key), () => setReason(""));
  const withdraw = useEscrowAction(escrow.id, (pid: string, key) => api.withdrawRefund(escrow.id, pid, key));
  const respond = useEscrowAction(escrow.id, (v: { pid: string; decision: "ACCEPT" | "REJECT" }, key) =>
    api.respondRefund(escrow.id, v.pid, v.decision, key));
  const pending = proposal?.status === "PENDING" ? proposal : null;
  return (
    <div>
      <h3 className="font-medium">Full refund</h3>
      <ProblemAlert error={propose.error ?? withdraw.error ?? respond.error} />
      {pending && (
        <p className="mt-1 text-sm">
          The {pending.proposer_role === "BUYER" ? "Buyer" : "Seller"} proposed a full refund: “{pending.reason}”
        </p>
      )}
      {actions.includes("RESPOND_REFUND") && pending && (
        <div className="mt-2 flex gap-2">
          <button type="button" className={buttonClass} disabled={respond.isPending}
            onClick={() => respond.mutate({ pid: pending.id, decision: "ACCEPT" })}>
            Accept full refund
          </button>
          <button type="button" className={dangerButtonClass} disabled={respond.isPending}
            onClick={() => respond.mutate({ pid: pending.id, decision: "REJECT" })}>
            Reject proposal
          </button>
        </div>
      )}
      {actions.includes("WITHDRAW_REFUND") && pending && (
        <button type="button" className={`${secondaryButtonClass} mt-2`} disabled={withdraw.isPending}
          onClick={() => withdraw.mutate(pending.id)}>
          Withdraw my proposal
        </button>
      )}
      {actions.includes("PROPOSE_REFUND") && (
        <form className="mt-2" onSubmit={(e) => {
          e.preventDefault();
          propose.mutate(reason);
        }}>
          <Field label="Reason for proposing a full refund">
            {(p) => <textarea {...p} rows={2} className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)} />}
          </Field>
          <button type="submit" className={secondaryButtonClass} disabled={propose.isPending || !reason.trim()}>
            Propose full refund
          </button>
        </form>
      )}
    </div>
  );
}
