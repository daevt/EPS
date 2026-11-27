import { useState } from "react";
import { api } from "../../../api/endpoints";
import type { EscrowDetail } from "../../../api/types";
import { Field, dangerButtonClass, inputClass, secondaryButtonClass } from "../../../components/Field";
import { ProblemAlert } from "../../../components/ProblemAlert";
import { useEscrowAction } from "../useEscrowAction";

/** B2: the Buyer cancels before any money can have been received (reason required). */
export function CancelEscrow({ escrow }: { escrow: EscrowDetail }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const cancel = useEscrowAction(escrow.id, (r: string, key) => api.cancel(escrow.id, r, key));
  if (!open) {
    return (
      <button type="button" className={secondaryButtonClass} onClick={() => setOpen(true)}>
        Cancel escrow…
      </button>
    );
  }
  return (
    <form onSubmit={(e) => {
      e.preventDefault();
      cancel.mutate(reason);
    }}>
      <h3 className="font-medium">Cancel this escrow</h3>
      <ProblemAlert error={cancel.error} />
      <Field label="Reason for cancelling">
        {(p) => <textarea {...p} rows={2} className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)} />}
      </Field>
      <button type="submit" className={dangerButtonClass} disabled={cancel.isPending || !reason.trim()}>
        Cancel escrow
      </button>
    </form>
  );
}
