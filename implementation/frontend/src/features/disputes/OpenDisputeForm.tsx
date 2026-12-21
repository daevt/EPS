import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/endpoints";
import type { EscrowDetail } from "../../api/types";
import { Field, dangerButtonClass, inputClass, secondaryButtonClass } from "../../components/Field";
import { FileUpload } from "../../components/FileUpload";
import { ProblemAlert } from "../../components/ProblemAlert";
import { useEscrowAction } from "../escrows/useEscrowAction";

/** U5: open the escrow's single dispute; optional proof becomes evidence revision 1. */
export function OpenDisputeForm({ escrow }: { escrow: EscrowDetail }) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [explanation, setExplanation] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const dispute = useEscrowAction(
    escrow.id,
    (v: { reason: string; explanation: string; files: File[] }, key) =>
      api.openDispute(escrow.id, v.reason, v.explanation, v.files, key),
    () => navigate(`/app/escrows/${escrow.id}/dispute`),
  );
  if (!open) {
    return (
      <button type="button" className={secondaryButtonClass} onClick={() => setOpen(true)}>
        Open a dispute…
      </button>
    );
  }
  return (
    <form onSubmit={(e) => {
      e.preventDefault();
      dispute.mutate({ reason, explanation, files });
    }}>
      <h3 className="font-medium">Open a dispute</h3>
      <p className="text-sm text-slate-600">
        Only one dispute can ever be opened for an escrow. Funds stay held until an Admin
        decides; a pending refund proposal will be cancelled.
      </p>
      <ProblemAlert error={dispute.error} />
      <Field label="Reason">
        {(p) => <textarea {...p} rows={2} maxLength={2000} className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)} />}
      </Field>
      <Field label="Explanation of your proof (needed if you attach files)">
        {(p) => <textarea {...p} rows={3} maxLength={4000} className={inputClass} value={explanation} onChange={(e) => setExplanation(e.target.value)} />}
      </Field>
      <FileUpload files={files} onChange={setFiles} />
      <button type="submit" className={dangerButtonClass} disabled={dispute.isPending || !reason.trim()}>
        Open dispute
      </button>
    </form>
  );
}
