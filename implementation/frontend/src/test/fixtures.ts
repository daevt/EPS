/** Typed sample payloads mirroring the backend contract (src/api/schema.d.ts). */
import type {
  AllowedAction,
  Dispute,
  EscrowDetail,
  EscrowState,
  EscrowSummary,
  Me,
  PaymentAttempt,
  Permission,
} from "../api/types";

export const ESCROW_ID = "11111111-1111-4111-8111-111111111111";
const NOW = "2026-11-25T09:00:00Z";

export function makeMe(role: "USER" | "ADMIN" = "USER", permissions: Permission[] = []): Me {
  return {
    id: "22222222-2222-4222-8222-222222222222",
    login_identifier: role === "ADMIN" ? "admin@eps.local" : "buyer@demo.local",
    display_name: role === "ADMIN" ? "Admin One" : "Bao Buyer",
    role,
    permissions,
    payout_destination: role === "USER" ? "SIM-BANK-0001" : null,
  };
}

export function makeAttempt(overrides: Partial<PaymentAttempt> = {}): PaymentAttempt {
  return {
    id: "33333333-3333-4333-8333-333333333333",
    reference: "PAY-ABC123",
    escrow_reference: "ESC-0001",
    kind: "FUNDING",
    provider: "BANK",
    amount_vnd: 2_500_000,
    status: "PENDING",
    retry_of: null,
    created_at: NOW,
    finalized_at: null,
    ...overrides,
  };
}

export function makeEscrow(overrides: Partial<EscrowDetail> = {}): EscrowDetail {
  return {
    id: ESCROW_ID,
    reference: "ESC-0001",
    my_role: "BUYER",
    counterparty: { id: "s", display_name: "Son Seller" },
    transaction_type: "GOODS",
    amount_vnd: 2_500_000,
    state: "AWAITING_SELLER" as EscrowState,
    has_open_dispute: false,
    has_pending_refund_proposal: false,
    allowed_actions: [] as AllowedAction[],
    updated_at: NOW,
    buyer: { id: "b", display_name: "Bao Buyer" },
    seller: { id: "s", display_name: "Son Seller" },
    deliverable_description: "1 handmade lamp",
    acceptance_criteria: "Works and matches the photos",
    terms_locked_at: null,
    policy_snapshot: { version: 1, evidence_required: false },
    funding_provider: null,
    payment_status: { current_attempt: null, is_pending: false },
    delivery: null,
    refund_proposal: null,
    dispute: null,
    simulated: true,
    ...overrides,
  };
}

export function makeSummary(overrides: Partial<EscrowSummary> = {}): EscrowSummary {
  const e = makeEscrow();
  return {
    id: e.id,
    reference: e.reference,
    my_role: e.my_role,
    counterparty: e.counterparty,
    transaction_type: e.transaction_type,
    amount_vnd: e.amount_vnd,
    state: e.state,
    has_open_dispute: false,
    has_pending_refund_proposal: false,
    allowed_actions: [],
    updated_at: e.updated_at,
    ...overrides,
  };
}

export function makeDispute(overrides: Partial<Dispute> = {}): Dispute {
  return {
    id: "44444444-4444-4444-8444-444444444444",
    escrow_id: ESCROW_ID,
    opener_role: "BUYER",
    reason: "Item never arrived",
    status: "OPEN",
    evidence_revision: 1,
    opened_at: NOW,
    resolved_at: null,
    evidence: [
      {
        id: "e1",
        revision: 1,
        author_role: "BUYER",
        explanation: "Tracking shows no delivery",
        files: [{ id: "f1", filename: "tracking.pdf", media_type: "application/pdf", size_bytes: 2048, download_url: "/api/v1/files/f1" }],
        created_at: NOW,
      },
    ],
    decision: null,
    ...overrides,
  };
}

export function problem(status: number, code: string, extra: Record<string, unknown> = {}) {
  return {
    type: `https://eps.local/problems/${code.toLowerCase()}`,
    title: "Error",
    status,
    code,
    correlation_id: "corr-1234",
    ...extra,
  };
}
