/** Friendly aliases for the generated OpenAPI types (src/api/schema.d.ts). */
import type { components } from "./schema";

type S = components["schemas"];

export type Me = S["Me"];
export type EnrollmentStarted = S["EnrollmentStarted"];
export type LoginChallenge = S["LoginChallenge"];
export type EscrowSummary = S["EscrowSummary"];
export type EscrowSummaryPage = S["EscrowSummaryPage"];
export type EscrowDetail = S["EscrowDetail"];
export type EscrowState = EscrowDetail["state"];
export type AllowedAction = EscrowDetail["allowed_actions"][number];
export type PaymentAttempt = S["PaymentAttemptOut"];
export type PaymentStatus = S["PaymentStatusOut"];
export type Delivery = S["DeliveryOut"];
export type EvidenceFile = S["EvidenceFileRef"];
export type RefundProposal = S["RefundProposalOut"];
export type Dispute = S["DisputeOut"];
export type DisputeEvidence = S["DisputeEvidenceOut"];
export type Notification = S["NotificationOut"];
export type AdminDisputeReview = S["AdminDisputeReview"];
export type PolicyVersion = S["PolicyVersionOut"];
export type Analytics = S["AnalyticsOut"];
export type AuditEventPage = S["AuditEventPage"];
export type AuditEvent = S["AuditEventOut"];
export type ReconciliationResult = S["ReconciliationResultOut"];
export type ReconciliationFlag = S["ReconciliationFlagOut"];
export type CreateEscrowRequest = S["CreateEscrowRequest"];
export type TransactionType = CreateEscrowRequest["transaction_type"];
export type Provider = PaymentAttempt["provider"];
export type Role = Me["role"];

export type Permission =
  | "DISPUTE_RESOLVE"
  | "POLICY_MANAGE"
  | "ANALYTICS_VIEW"
  | "AUDIT_VIEW"
  | "RECONCILE";
