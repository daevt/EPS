import type { EscrowState } from "../api/types";

export const STATE_LABEL: Record<EscrowState, string> = {
  AWAITING_SELLER: "Awaiting Seller",
  AWAITING_FUNDING: "Awaiting funding",
  FUNDING_PENDING: "Funding pending",
  HELD: "Funds held",
  DELIVERED: "Delivered",
  RELEASE_PENDING: "Release pending",
  REFUND_PENDING: "Refund pending",
  RELEASED: "Released",
  REFUNDED: "Refunded",
  CANCELLED: "Cancelled",
};

const TONE: Record<EscrowState, string> = {
  AWAITING_SELLER: "bg-slate-100 text-slate-800",
  AWAITING_FUNDING: "bg-slate-100 text-slate-800",
  FUNDING_PENDING: "bg-amber-100 text-amber-900",
  HELD: "bg-blue-100 text-blue-900",
  DELIVERED: "bg-blue-100 text-blue-900",
  RELEASE_PENDING: "bg-amber-100 text-amber-900",
  REFUND_PENDING: "bg-amber-100 text-amber-900",
  RELEASED: "bg-green-100 text-green-900",
  REFUNDED: "bg-green-100 text-green-900",
  CANCELLED: "bg-slate-200 text-slate-700",
};

export function StateBadge({ state }: { state: EscrowState }) {
  return (
    <span className={`inline-block rounded px-2 py-0.5 text-xs font-medium ${TONE[state]}`}>
      {STATE_LABEL[state]}
    </span>
  );
}
