import { useQueryClient } from "@tanstack/react-query";
import { useIdempotentMutation } from "../../api/client";
import { keys } from "../../api/queryClient";
import type { EscrowDetail } from "../../api/types";

function isEscrowDetail(value: unknown): value is EscrowDetail {
  return typeof value === "object" && value !== null && "allowed_actions" in value && "state" in value;
}

/**
 * One user action on an escrow = one Idempotency-Key, reused if the user retries after an
 * error. On success the server's new escrow state replaces the cached one and lists refresh.
 */
export function useEscrowAction<TData, TVars>(
  escrowId: string,
  fn: (vars: TVars, key: string) => Promise<TData>,
  onDone?: (data: TData) => void,
) {
  const qc = useQueryClient();
  return useIdempotentMutation<TData, TVars>(fn, {
    onSuccess: (data) => {
      if (isEscrowDetail(data)) qc.setQueryData(keys.escrow(escrowId), data);
      qc.invalidateQueries({ queryKey: keys.escrow(escrowId) });
      qc.invalidateQueries({ queryKey: keys.escrowsAll });
      qc.invalidateQueries({ queryKey: keys.notifications });
      onDone?.(data);
    },
  });
}
