import { useState } from "react";
import { api } from "../../../api/endpoints";
import type { EscrowDetail } from "../../../api/types";
import { Field, buttonClass, dangerButtonClass, inputClass } from "../../../components/Field";
import { ProblemAlert } from "../../../components/ProblemAlert";
import { useEscrowAction } from "../useEscrowAction";

/** S1: the Seller accepts the terms or rejects them with a reason. */
export function AcceptRejectTerms({ escrow, canAccept, canReject }: {
  escrow: EscrowDetail;
  canAccept: boolean;
  canReject: boolean;
}) {
  const [reason, setReason] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const respond = useEscrowAction(escrow.id, (body: { decision: "ACCEPT" | "REJECT"; reason?: string }, key) =>
    api.respondToTerms(escrow.id, body, key));
  return (
    <div>
      <h3 className="font-medium">Respond to the terms</h3>
      <ProblemAlert error={respond.error} />
      <div className="mt-2 flex gap-2">
        {canAccept && (
          <button type="button" className={buttonClass} disabled={respond.isPending}
            onClick={() => respond.mutate({ decision: "ACCEPT" })}>
            Accept terms
          </button>
        )}
        {canReject && !rejecting && (
          <button type="button" className={dangerButtonClass} onClick={() => setRejecting(true)}>
            Reject…
          </button>
        )}
      </div>
      {rejecting && (
        <form className="mt-3" onSubmit={(e) => {
          e.preventDefault();
          respond.mutate({ decision: "REJECT", reason });
        }}>
          <Field label="Reason for rejecting">
            {(p) => <textarea {...p} rows={2} className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)} />}
          </Field>
          <button type="submit" className={dangerButtonClass} disabled={respond.isPending || !reason.trim()}>
            Reject terms
          </button>
        </form>
      )}
    </div>
  );
}
