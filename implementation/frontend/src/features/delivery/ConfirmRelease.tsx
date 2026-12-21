import { useState } from "react";
import { api } from "../../api/endpoints";
import type { EscrowDetail } from "../../api/types";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { buttonClass } from "../../components/Field";
import { Money } from "../../components/Money";
import { ProblemAlert } from "../../components/ProblemAlert";
import { useEscrowAction } from "../escrows/useEscrowAction";

/** B4: the Buyer accepts the delivery; the full release is reserved and sent to the Bank. */
export function ConfirmRelease({ escrow }: { escrow: EscrowDetail }) {
  const [open, setOpen] = useState(false);
  const release = useEscrowAction(escrow.id, (_: void, key) => api.release(escrow.id, key), () => setOpen(false));
  return (
    <div>
      <h3 className="font-medium">Accept delivery</h3>
      <ProblemAlert error={release.error} />
      <button type="button" className={`${buttonClass} mt-2`} onClick={() => setOpen(true)}>
        Accept and release funds…
      </button>
      <ConfirmDialog
        open={open}
        title="Release the funds to the Seller?"
        confirmLabel="Release funds"
        busy={release.isPending}
        onCancel={() => setOpen(false)}
        onConfirm={() => release.mutate()}
      >
        The full amount of <Money amount={escrow.amount_vnd} /> will be released to the Seller's
        simulated account. This cannot be undone, and a refund will no longer be possible.
      </ConfirmDialog>
    </div>
  );
}
