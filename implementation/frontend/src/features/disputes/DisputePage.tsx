import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import { ProblemAlert } from "../../components/ProblemAlert";
import { EvidenceForm } from "./EvidenceForm";
import { EvidenceList } from "./EvidenceList";

/** /app/escrows/:id/dispute — U5/U6 view for both parties. */
export function DisputePage() {
  const { id = "" } = useParams();
  const escrow = useQuery({ queryKey: keys.escrow(id), queryFn: () => api.escrow(id) });
  const disputeId = escrow.data?.dispute?.id;
  const dispute = useQuery({
    queryKey: keys.dispute(disputeId ?? ""),
    queryFn: () => api.dispute(disputeId!),
    enabled: !!disputeId,
  });
  const d = dispute.data;
  const canSubmit = !!escrow.data?.allowed_actions.includes("SUBMIT_EVIDENCE") && d?.status === "OPEN";
  return (
    <section>
      <Link to={`/app/escrows/${id}`} className="text-sm underline">
        ← Back to escrow {escrow.data?.reference}
      </Link>
      <h1 className="mt-2 text-2xl font-semibold">Dispute</h1>
      <ProblemAlert error={(escrow.error ?? dispute.error) as ApiError | null} />
      {escrow.isSuccess && !disputeId && <p className="mt-4">No dispute has been opened for this escrow.</p>}
      {d && (
        <>
          <p className="mt-2 text-sm">
            Opened by the {d.opener_role === "BUYER" ? "Buyer" : "Seller"}: “{d.reason}”
          </p>
          <p className="text-sm">
            Status: <strong>{d.status === "OPEN" ? "Open — awaiting Admin decision" : "Resolved"}</strong>
            {" · "}Current evidence revision: {d.evidence_revision}
          </p>
          {d.decision && (
            <div className="mt-3 rounded border border-indigo-200 bg-indigo-50 p-3 text-sm">
              <p className="font-medium">
                Decision: full {d.decision.outcome === "RELEASE" ? "release to the Seller" : "refund to the Buyer's original source"}
              </p>
              <p>Reason: {d.decision.reason}</p>
            </div>
          )}
          <h2 className="mt-6 text-lg font-semibold">Evidence</h2>
          <EvidenceList evidence={d.evidence} />
          {canSubmit && (
            <div className="mt-6 rounded border bg-white p-4">
              <EvidenceForm disputeId={d.id} escrowId={id} />
            </div>
          )}
        </>
      )}
    </section>
  );
}
