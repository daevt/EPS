/** TanStack Query client and query-key factory (plan.md §5.2: server state only). */
import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { ApiError } from "./client";

export const keys = {
  me: ["me"] as const,
  escrows: (filters: object = {}) => ["escrows", filters] as const,
  escrowsAll: ["escrows"] as const,
  escrow: (id: string) => ["escrow", id] as const,
  dispute: (id: string) => ["dispute", id] as const,
  notifications: ["notifications"] as const,
  admin: {
    disputes: (status?: string) => ["admin", "disputes", status ?? "ALL"] as const,
    dispute: (id: string) => ["admin", "dispute", id] as const,
    policy: ["admin", "policy"] as const,
    policyHistory: ["admin", "policy", "history"] as const,
    analytics: (filters: object) => ["admin", "analytics", filters] as const,
    audit: (filters: object) => ["admin", "audit", filters] as const,
    attempts: (status?: string) => ["admin", "attempts", status ?? "DEFAULT"] as const,
    flags: (status?: string) => ["admin", "flags", status ?? "ALL"] as const,
  },
};

/**
 * ``onUnauthorized`` runs when any request answers 401 after the session was assumed valid
 * (expired/revoked session): the app clears the cached user and sends the user to /login.
 */
export function createQueryClient(onUnauthorized?: () => void): QueryClient {
  const handle = (error: unknown, isMeQuery = false) => {
    if (error instanceof ApiError && error.problem.status === 401 && !isMeQuery) onUnauthorized?.();
  };
  return new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => handle(error, query.queryKey[0] === "me"),
    }),
    mutationCache: new MutationCache({ onError: (error) => handle(error) }),
    defaultOptions: {
      queries: {
        retry: (count, error) =>
          !(error instanceof ApiError && error.problem.status > 0 && error.problem.status < 500) &&
          count < 2,
        refetchOnWindowFocus: false,
      },
    },
  });
}
