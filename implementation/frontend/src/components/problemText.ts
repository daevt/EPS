/** Human text for stable backend problem codes (docs/api.md §4). Unknown codes fall back to
 * the server's own `detail`, then to a generic message. */
import type { ApiError } from "../api/client";

export const PROBLEM_TEXT: Record<string, string> = {
  NETWORK_ERROR: "The server could not be reached. Check your connection and try again.",
  UNAUTHENTICATED: "Your session has ended. Please sign in again.",
  INVALID_CREDENTIALS: "The login or password is incorrect.",
  CHALLENGE_INVALID: "This sign-in attempt expired. Please start again.",
  MFA_INVALID: "That authenticator code is not valid. Use the current 6-digit code.",
  ACCOUNT_LOCKED: "Too many failed attempts. The account is locked for 15 minutes.",
  ENROLLMENT_INVALID: "This registration link is not valid. Please register again.",
  ENROLLMENT_EXPIRED: "Registration expired. Please register again.",
  IDENTIFIER_UNAVAILABLE: "This login identifier cannot be used. Choose another one.",
  PASSWORD_TOO_SHORT: "The password must have at least 8 characters.",
  PASSWORD_TOO_LONG: "The password is too long.",
  CSRF_INVALID: "Your session token is out of date. Reload the page and try again.",
  PERMISSION_REQUIRED: "You do not have permission for this action.",
  ROLE_REQUIRED: "This area is not available for your account type.",
  ADMIN_NOT_PARTICIPANT: "Admin accounts cannot take part in escrows.",
  NOT_FOUND: "Not found, or you do not have access to it.",
  NOT_BUYER: "Only the Buyer can do this.",
  NOT_SELLER: "Only the Seller can do this.",
  NOT_PROPOSER: "Only the person who proposed the refund can withdraw it.",
  SELF_APPROVAL: "You cannot respond to your own proposal.",
  INVALID_STATE: "This action is no longer possible in the escrow's current state.",
  PAYOUT_RESERVED: "A payout is already reserved for this escrow.",
  BLOCKED_BY_DISPUTE: "An open dispute blocks this action.",
  BLOCKED_BY_PROPOSAL: "A pending refund proposal blocks this action.",
  FUNDING_UNRESOLVED: "Funding is still awaiting the provider's confirmation.",
  ATTEMPT_ACTIVE: "Another payment for this escrow is still awaiting confirmation.",
  EVIDENCE_NOT_SATISFIED: "The recorded delivery does not meet the evidence policy.",
  EVIDENCE_REQUIRED: "This escrow's policy requires at least one evidence file.",
  PROPOSAL_PENDING: "Another refund proposal is already pending.",
  PROPOSAL_NOT_PENDING: "This refund proposal is no longer pending.",
  DISPUTE_EXISTS: "A dispute was already opened for this escrow.",
  DISPUTE_CLOSED: "The dispute has been decided; evidence can no longer be added.",
  DISPUTE_RESOLVED: "This dispute already has a final decision.",
  STALE_EVIDENCE_REVISION: "New evidence was added since you started reviewing. Review it first.",
  STALE_POLICY_VERSION: "Another Admin changed the policy. Review the current version first.",
  RETRY_NOT_ALLOWED: "A retry is only possible after a provider-confirmed failure.",
  IDEMPOTENCY_KEY_REUSED: "This request conflicts with an earlier one. Reload and try again.",
  REASON_REQUIRED: "A reason is required.",
  SELF_TRADE: "Buyer and Seller must be different accounts.",
  UNKNOWN_SELLER: "No active account matches that Seller login.",
  UNKNOWN_BUYER: "No active account matches that Buyer login.",
  ADMIN_PARTY: "Admin accounts cannot be escrow parties.",
  INVALID_AMOUNT: "Enter a whole amount in VND greater than 0.",
  TERMS_NOT_CONFIRMED: "Confirm the escrow terms before funding.",
  TOO_MANY_FILES: "At most 5 files can be attached.",
  FILE_TOO_LARGE: "Each file must be 10 MB or smaller.",
  FILE_TYPE_NOT_ALLOWED: "Only PDF, PNG, JPEG or plain-text files are accepted.",
  EMPTY_FILE: "Empty files cannot be uploaded.",
  INVALID_EXPLANATION: "Enter an explanation (up to 4000 characters).",
  INVALID_INTERVAL: "The start of the period must be before its end.",
  TEMPORARILY_UNAVAILABLE: "This information is temporarily unavailable. Try again shortly.",
  DATABASE_UNAVAILABLE: "The service is temporarily unavailable. Try again shortly.",
  VALIDATION_FAILED: "Some fields need attention.",
};

export function problemMessage(error: ApiError): string {
  return (
    PROBLEM_TEXT[error.problem.code] ?? error.problem.detail ?? "Something went wrong. Please try again."
  );
}

/** Field-level messages from a 422 problem, keyed by field name. */
export function fieldErrors(error: ApiError | null | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  for (const e of error?.problem.errors ?? []) {
    const field = e.field.split(".").pop() ?? e.field;
    out[field] ??= e.message;
  }
  return out;
}
