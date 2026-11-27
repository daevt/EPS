/**
 * EPS API client (plan.md §5.2).
 *
 * - Sends cookies; adds X-CSRF-Token (double-submit) on mutating requests.
 * - Adds Idempotency-Key when given; `useIdempotentMutation` keeps ONE key per user action
 *   and reuses it on retry until the action succeeds.
 * - Parses RFC 9457 problem+json into a typed ApiError.
 *
 * Business rules never live here: the backend decides; this layer only transports.
 */
import { useMutation, type UseMutationOptions } from "@tanstack/react-query";
import { useRef } from "react";

export const API_BASE: string = import.meta.env.VITE_API_BASE ?? "/api/v1";
const CSRF_COOKIE = "eps_csrf";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export interface ApiProblem {
  status: number;
  code: string;
  title?: string;
  detail?: string;
  errors?: { field: string; message: string }[];
  correlationId?: string;
}

export class ApiError extends Error {
  readonly problem: ApiProblem;

  constructor(problem: ApiProblem) {
    super(problem.detail ?? problem.code);
    this.name = "ApiError";
    this.problem = problem;
  }
}

export interface ApiRequest {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  idempotencyKey?: string;
  signal?: AbortSignal;
}

export function readCookie(name: string): string | undefined {
  const prefix = `${name}=`;
  for (const part of document.cookie.split(";")) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) return decodeURIComponent(trimmed.slice(prefix.length));
  }
  return undefined;
}

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

async function toProblem(res: Response): Promise<ApiProblem> {
  try {
    const data = (await res.json()) as Record<string, unknown>;
    return {
      status: typeof data.status === "number" ? data.status : res.status,
      code: typeof data.code === "string" ? data.code : "HTTP_ERROR",
      title: typeof data.title === "string" ? data.title : undefined,
      detail: typeof data.detail === "string" ? data.detail : undefined,
      errors: Array.isArray(data.errors) ? (data.errors as ApiProblem["errors"]) : undefined,
      correlationId: typeof data.correlation_id === "string" ? data.correlation_id : undefined,
    };
  } catch {
    return { status: res.status, code: "HTTP_ERROR" };
  }
}

export async function apiFetch<T>(path: string, req: ApiRequest = {}): Promise<T> {
  const method = req.method ?? "GET";
  const headers = new Headers({ Accept: "application/json" });
  let body: BodyInit | undefined;

  if (!SAFE_METHODS.has(method)) {
    const csrf = readCookie(CSRF_COOKIE);
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  if (req.idempotencyKey) headers.set("Idempotency-Key", req.idempotencyKey);
  if (req.body instanceof FormData) {
    body = req.body; // browser sets the multipart boundary
  } else if (req.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(req.body);
  }

  let res: Response;
  try {
    res = await fetch(new URL(`${API_BASE}${path}`, window.location.origin), {
      method,
      headers,
      body,
      credentials: "include",
      signal: req.signal,
    });
  } catch {
    throw new ApiError({ status: 0, code: "NETWORK_ERROR", detail: "Network request failed" });
  }

  if (!res.ok) throw new ApiError(await toProblem(res));
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Stable fingerprint of a request's content; Files are identified by their metadata. */
export function requestFingerprint(value: unknown): string {
  return JSON.stringify(value ?? null, (_key, v: unknown) => {
    if (typeof File !== "undefined" && v instanceof File) {
      return { file: v.name, size: v.size, type: v.type, modified: v.lastModified };
    }
    if (Array.isArray(v) || v === null || typeof v !== "object") return v;
    // sort keys so {a, b} and {b, a} are the same request
    return Object.fromEntries(Object.entries(v as Record<string, unknown>).sort(([a], [b]) => a.localeCompare(b)));
  });
}

/**
 * Mutation hook with one Idempotency-Key per user action (FR-028).
 *
 * The key is reused ONLY when the same request content is sent again (a retry after a
 * timeout or error), so the server recognises it. If the user changes the content — e.g.
 * re-decides after STALE_EVIDENCE_REVISION — a fresh key is used; reusing the old one would
 * be rejected as IDEMPOTENCY_KEY_REUSED. The key is discarded after success.
 *
 * Callers MUST pass the complete request content as `variables` (not via closures), so the
 * fingerprint sees every field.
 */
export function useIdempotentMutation<TData, TVariables>(
  mutationFn: (variables: TVariables, idempotencyKey: string) => Promise<TData>,
  options?: Omit<UseMutationOptions<TData, ApiError, TVariables>, "mutationFn">,
) {
  const keyRef = useRef<{ key: string; fingerprint: string } | null>(null);
  return useMutation<TData, ApiError, TVariables>({
    ...options,
    mutationFn: (variables) => {
      const fingerprint = requestFingerprint(variables);
      if (keyRef.current?.fingerprint !== fingerprint) {
        keyRef.current = { key: newIdempotencyKey(), fingerprint };
      }
      return mutationFn(variables, keyRef.current.key);
    },
    onSuccess: (...args) => {
      keyRef.current = null;
      return options?.onSuccess?.(...args);
    },
  });
}
