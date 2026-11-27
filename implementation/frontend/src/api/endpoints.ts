/**
 * One typed function per backend operation. Components call these through TanStack Query;
 * they never decide business rules (plan.md §5.2).
 */
import { apiFetch } from "./client";
import type {
  AdminDisputeReview,
  Analytics,
  AuditEventPage,
  CreateEscrowRequest,
  Dispute,
  DisputeEvidence,
  EnrollmentStarted,
  EscrowDetail,
  EscrowState,
  EscrowSummaryPage,
  LoginChallenge,
  Me,
  Notification,
  PaymentAttempt,
  PolicyVersion,
  Provider,
  ReconciliationFlag,
  ReconciliationResult,
  RefundProposal,
} from "./types";

type Key = string;

function qs(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") search.set(k, String(v));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

function form(fields: Record<string, string | undefined>, files: File[] = []): FormData {
  const data = new FormData();
  for (const [k, v] of Object.entries(fields)) if (v !== undefined) data.append(k, v);
  for (const f of files) data.append("files", f);
  return data;
}

export const api = {
  // ----------------------------------------------------------------- auth (U1–U3)
  me: () => apiFetch<Me>("/auth/me"),
  register: (body: { login_identifier: string; display_name: string; password: string }) =>
    apiFetch<EnrollmentStarted>("/auth/register", { method: "POST", body }),
  verifyEnrollment: (body: { enrollment_token: string; code: string }) =>
    apiFetch<{ status: "ACTIVE"; login_identifier: string }>("/auth/register/verify-mfa", {
      method: "POST",
      body,
    }),
  login: (body: { login_identifier: string; password: string }) =>
    apiFetch<LoginChallenge>("/auth/login", { method: "POST", body }),
  loginMfa: (body: { challenge_token: string; code: string }) =>
    apiFetch<Me>("/auth/login/mfa", { method: "POST", body }),
  logout: () => apiFetch<void>("/auth/logout", { method: "POST" }),

  // ----------------------------------------------------------------- escrows (U4, B1–B4, S1–S2)
  listEscrows: (p: { role?: "BUYER" | "SELLER"; state?: EscrowState; cursor?: string | null }) =>
    apiFetch<EscrowSummaryPage>(`/escrows${qs({ ...p, limit: 20 })}`),
  escrow: (id: string) => apiFetch<EscrowDetail>(`/escrows/${id}`),
  createEscrow: (body: CreateEscrowRequest, key: Key) =>
    apiFetch<EscrowDetail>("/escrows", { method: "POST", body, idempotencyKey: key }),
  respondToTerms: (id: string, body: { decision: "ACCEPT" | "REJECT"; reason?: string }, key: Key) =>
    apiFetch<EscrowDetail>(`/escrows/${id}/seller-response`, {
      method: "POST",
      body,
      idempotencyKey: key,
    }),
  cancel: (id: string, reason: string, key: Key) =>
    apiFetch<EscrowDetail>(`/escrows/${id}/cancel`, {
      method: "POST",
      body: { reason },
      idempotencyKey: key,
    }),
  fund: (id: string, provider: Provider, key: Key) =>
    apiFetch<EscrowDetail>(`/escrows/${id}/funding`, {
      method: "POST",
      body: { provider, terms_confirmed: true },
      idempotencyKey: key,
    }),
  recordDelivery: (id: string, explanation: string, files: File[], key: Key) =>
    apiFetch<EscrowDetail>(`/escrows/${id}/delivery`, {
      method: "POST",
      body: form({ explanation }, files),
      idempotencyKey: key,
    }),
  release: (id: string, key: Key) =>
    apiFetch<EscrowDetail>(`/escrows/${id}/release`, { method: "POST", idempotencyKey: key }),

  // ----------------------------------------------------------------- refunds (U7/U8)
  proposeRefund: (id: string, reason: string, key: Key) =>
    apiFetch<RefundProposal>(`/escrows/${id}/refund-proposals`, {
      method: "POST",
      body: { reason },
      idempotencyKey: key,
    }),
  withdrawRefund: (id: string, pid: string, key: Key) =>
    apiFetch<RefundProposal>(`/escrows/${id}/refund-proposals/${pid}/withdraw`, {
      method: "POST",
      idempotencyKey: key,
    }),
  respondRefund: (id: string, pid: string, decision: "ACCEPT" | "REJECT", key: Key) =>
    apiFetch<EscrowDetail>(`/escrows/${id}/refund-proposals/${pid}/response`, {
      method: "POST",
      body: { decision },
      idempotencyKey: key,
    }),

  // ----------------------------------------------------------------- disputes (U5/U6)
  openDispute: (id: string, reason: string, explanation: string, files: File[], key: Key) =>
    apiFetch<Dispute>(`/escrows/${id}/dispute`, {
      method: "POST",
      body: form({ reason, explanation: explanation.trim() ? explanation : undefined }, files),
      idempotencyKey: key,
    }),
  dispute: (disputeId: string) => apiFetch<Dispute>(`/disputes/${disputeId}`),
  addEvidence: (disputeId: string, explanation: string, files: File[], key: Key) =>
    apiFetch<DisputeEvidence>(`/disputes/${disputeId}/evidence`, {
      method: "POST",
      body: form({ explanation }, files),
      idempotencyKey: key,
    }),

  // ----------------------------------------------------------------- notifications
  notifications: () => apiFetch<Notification[]>("/notifications"),
  markRead: (id: string) => apiFetch<void>(`/notifications/${id}/read`, { method: "POST" }),

  // ----------------------------------------------------------------- admin (A1–A5)
  adminDisputes: (status?: "OPEN" | "RESOLVED") =>
    apiFetch<Dispute[]>(`/admin/disputes${qs({ status })}`),
  adminDispute: (id: string) => apiFetch<AdminDisputeReview>(`/admin/disputes/${id}`),
  decideDispute: (
    id: string,
    body: { outcome: "RELEASE" | "REFUND"; reason: string; reviewed_revision: number },
    key: Key,
  ) =>
    apiFetch<EscrowDetail>(`/admin/disputes/${id}/decision`, {
      method: "POST",
      body,
      idempotencyKey: key,
    }),
  policy: () => apiFetch<PolicyVersion>("/admin/policy"),
  policyHistory: () => apiFetch<PolicyVersion[]>("/admin/policy/versions"),
  publishPolicy: (
    body: {
      base_version: number;
      goods_evidence_required: boolean;
      services_evidence_required: boolean;
      change_reason: string;
    },
    key: Key,
  ) => apiFetch<PolicyVersion>("/admin/policy/versions", { method: "POST", body, idempotencyKey: key }),
  analytics: (p: { from: string; to: string; transaction_type?: string }) =>
    apiFetch<Analytics>(`/admin/analytics${qs(p)}`),
  auditEvents: (p: {
    escrow_reference?: string;
    event_type?: string;
    from?: string;
    to?: string;
    cursor?: string | null;
  }) => apiFetch<AuditEventPage>(`/admin/audit-events${qs({ ...p, limit: 50 })}`),
  attempts: (status?: string) => apiFetch<PaymentAttempt[]>(`/admin/payment-attempts${qs({ status })}`),
  queryAttempt: (id: string, key: Key) =>
    apiFetch<ReconciliationResult>(`/admin/payment-attempts/${id}/status-query`, {
      method: "POST",
      idempotencyKey: key,
    }),
  retryAttempt: (id: string, reason: string, key: Key) =>
    apiFetch<PaymentAttempt>(`/admin/payment-attempts/${id}/retry`, {
      method: "POST",
      body: { reason },
      idempotencyKey: key,
    }),
  flags: (status?: "OPEN" | "CLOSED") =>
    apiFetch<ReconciliationFlag[]>(`/admin/reconciliation-flags${qs({ status })}`),
};
