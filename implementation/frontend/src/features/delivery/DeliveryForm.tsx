import { useState } from "react";
import { api } from "../../api/endpoints";
import type { EscrowDetail } from "../../api/types";
import { Field, buttonClass, inputClass } from "../../components/Field";
import { FileUpload } from "../../components/FileUpload";
import { ProblemAlert } from "../../components/ProblemAlert";
import { fieldErrors } from "../../components/problemText";
import { useEscrowAction } from "../escrows/useEscrowAction";

/** S2: the Seller records delivery. Never moves money. */
export function DeliveryForm({ escrow }: { escrow: EscrowDetail }) {
  const [explanation, setExplanation] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const required = escrow.policy_snapshot?.evidence_required ?? false;
  const record = useEscrowAction(escrow.id, (v: { explanation: string; files: File[] }, key) =>
    api.recordDelivery(escrow.id, v.explanation, v.files, key));
  const errors = fieldErrors(record.error);
  return (
    <form onSubmit={(e) => {
      e.preventDefault();
      record.mutate({ explanation, files });
    }}>
      <h3 className="font-medium">Record delivery / completion</h3>
      <p className="text-sm text-slate-600">
        {required
          ? "This escrow's policy requires at least one evidence file."
          : "Evidence files are optional for this escrow."}{" "}
        Recording delivery does not release any money; the Buyer must accept it.
      </p>
      <ProblemAlert error={record.error} />
      <Field label="Delivery explanation" error={errors.explanation}>
        {(p) => <textarea {...p} rows={3} maxLength={4000} className={inputClass} value={explanation} onChange={(e) => setExplanation(e.target.value)} />}
      </Field>
      <FileUpload files={files} onChange={setFiles} required={required} />
      <button type="submit" className={buttonClass} disabled={record.isPending || !explanation.trim()}>
        Record delivery
      </button>
    </form>
  );
}
