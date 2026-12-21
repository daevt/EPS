/**
 * Client for the simulated providers' tester control API (FR-031, research.md R13).
 * Talks ONLY to /mock-api (proxied to the mock-providers service). It deliberately imports
 * nothing from the EPS app: no EPS session, CSRF or idempotency code.
 */
export const MOCK_BASE: string = import.meta.env.VITE_MOCK_API_BASE ?? "/mock-api";

export type MockProvider = "BANK" | "GATEWAY";
export type DispatchMode = "NORMAL" | "TIMEOUT";

export interface Instruction {
  id: string;
  provider: MockProvider;
  eps_reference: string;
  provider_ref: string | null;
  kind: "FUNDING" | "RELEASE" | "REFUND";
  amount_vnd: number;
  currency: string;
  counterparty_ref: string | null;
  status: "PENDING" | "SUCCEEDED" | "FAILED";
  has_held_callback: boolean;
  created_at: string | null;
}

export interface ProviderMode {
  provider: MockProvider;
  dispatch_mode: DispatchMode;
}

export interface ActionResult {
  instruction?: Instruction;
  callback?: { status_code?: number; response?: { outcome?: string } } | null;
  held?: boolean;
}

export class MockError extends Error {}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(new URL(`${MOCK_BASE}${path}`, window.location.origin), {
      headers: { "Content-Type": "application/json" },
      ...init,
    });
  } catch {
    throw new MockError("The simulated providers are not reachable.");
  }
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      /* keep HTTP status */
    }
    throw new MockError(detail);
  }
  return (await res.json()) as T;
}

/** Button label -> control endpoint. One click = one provider-side event. */
export const ACTIONS = [
  { id: "succeed", label: "Succeed", path: "succeed", pendingOnly: true },
  { id: "succeed-hold", label: "Succeed (hold callback)", path: "succeed?hold=true", pendingOnly: true },
  { id: "fail", label: "Fail (no money moved)", path: "fail", pendingOnly: true },
  { id: "fail-hold", label: "Fail (hold callback)", path: "fail?hold=true", pendingOnly: true },
  { id: "keep-pending", label: "Keep pending", path: "keep-pending", pendingOnly: true },
  { id: "deliver-held", label: "Deliver held callback", path: "deliver-held", heldOnly: true },
  { id: "resend", label: "Resend (duplicate)", path: "resend" },
  { id: "resend-new-id", label: "Resend with new id", path: "resend-new-id" },
  { id: "send-mismatch", label: "Send mismatch", path: "send-mismatch" },
  { id: "send-contradiction", label: "Send contradiction", path: "send-contradiction" },
] as const;

export const mock = {
  providers: () => call<ProviderMode[]>("/control/providers"),
  setMode: (provider: MockProvider, mode: DispatchMode) =>
    call<ProviderMode>(`/control/providers/${provider.toLowerCase()}/dispatch-mode`, {
      method: "PUT",
      body: JSON.stringify({ mode }),
    }),
  instructions: () => call<Instruction[]>("/control/instructions"),
  act: (instructionId: string, path: string) =>
    call<ActionResult>(`/control/instructions/${instructionId}/${path}`, { method: "POST" }),
};
