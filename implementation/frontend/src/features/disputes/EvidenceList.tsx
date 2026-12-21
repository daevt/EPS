import type { DisputeEvidence } from "../../api/types";

/** Append-only evidence in revision order, with file downloads (authorized by the server). */
export function EvidenceList({ evidence, highlightFrom }: {
  evidence: DisputeEvidence[];
  highlightFrom?: number;
}) {
  if (evidence.length === 0) return <p className="text-sm text-slate-600">No evidence submitted yet.</p>;
  return (
    <ol className="space-y-3">
      {evidence.map((e) => {
        const isNew = highlightFrom !== undefined && e.revision > highlightFrom;
        return (
          <li key={e.id} className={`rounded border bg-white p-3 ${isNew ? "border-amber-500 ring-2 ring-amber-300" : ""}`}
            data-testid={`evidence-${e.revision}`}>
            <p className="text-xs text-slate-500">
              Revision {e.revision} · {e.author_role === "BUYER" ? "Buyer" : "Seller"} ·{" "}
              {new Date(e.created_at).toLocaleString()}
              {isNew && <strong className="ml-2 text-amber-800">New since your review</strong>}
            </p>
            <p className="mt-1 whitespace-pre-wrap text-sm">{e.explanation}</p>
            {e.files.length > 0 && (
              <ul className="mt-2 text-sm">
                {e.files.map((f) => (
                  <li key={f.id}>
                    <a href={f.download_url} className="text-indigo-700 underline">
                      {f.filename}
                    </a>{" "}
                    <span className="text-xs text-slate-500">({Math.ceil(f.size_bytes / 1024)} KB)</span>
                  </li>
                ))}
              </ul>
            )}
          </li>
        );
      })}
    </ol>
  );
}
