import type { ApiError } from "../api/client";
import { problemMessage } from "./problemText";

/** Renders a backend problem (RFC 9457) as an accessible alert. */
export function ProblemAlert({ error, id }: { error: ApiError | null | undefined; id?: string }) {
  if (!error) return null;
  return (
    <div
      id={id}
      role="alert"
      className="mb-4 rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800"
    >
      <p>{problemMessage(error)}</p>
      {error.problem.correlationId && (
        <p className="mt-1 text-xs text-red-600">Reference: {error.problem.correlationId}</p>
      )}
    </div>
  );
}
