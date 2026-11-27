import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useIdempotentMutation } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import type { DisputeEvidence } from "../../api/types";
import { Field, buttonClass, inputClass } from "../../components/Field";
import { FileUpload } from "../../components/FileUpload";
import { ProblemAlert } from "../../components/ProblemAlert";

/** U6: append evidence (explanation + optional files) while the dispute is OPEN. */
export function EvidenceForm({ disputeId, escrowId }: { disputeId: string; escrowId: string }) {
  const qc = useQueryClient();
  const [explanation, setExplanation] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const submit = useIdempotentMutation<DisputeEvidence, { explanation: string; files: File[] }>(
    (v, key) => api.addEvidence(disputeId, v.explanation, v.files, key),
    {
      onSuccess: () => {
        setExplanation("");
        setFiles([]);
        qc.invalidateQueries({ queryKey: keys.dispute(disputeId) });
        qc.invalidateQueries({ queryKey: keys.escrow(escrowId) });
      },
    },
  );
  return (
    <form onSubmit={(e) => {
      e.preventDefault();
      submit.mutate({ explanation, files });
    }}>
      <h2 className="text-lg font-semibold">Add evidence</h2>
      <ProblemAlert error={submit.error} />
      <Field label="Explanation">
        {(p) => <textarea {...p} rows={3} maxLength={4000} className={inputClass} value={explanation} onChange={(e) => setExplanation(e.target.value)} />}
      </Field>
      <FileUpload files={files} onChange={setFiles} />
      <button type="submit" className={buttonClass} disabled={submit.isPending || !explanation.trim()}>
        Submit evidence
      </button>
    </form>
  );
}
