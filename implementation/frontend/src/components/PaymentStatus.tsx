import type { PaymentStatus as PaymentStatusData } from "../api/types";
import { Money } from "./Money";

const KIND: Record<string, string> = { FUNDING: "Funding", RELEASE: "Release", REFUND: "Refund" };
const PROVIDER: Record<string, string> = { BANK: "Simulated Bank", GATEWAY: "Simulated Gateway" };

/**
 * PENDING/UNKNOWN always reads "Awaiting provider confirmation — ref PAY-…", never "Paid"
 * (plan.md §5.2, U4-AC2). Only a provider-confirmed SUCCEEDED attempt reads "Confirmed".
 */
export function paymentText(status: PaymentStatusData): string | null {
  const a = status.current_attempt;
  if (!a) return null;
  if (a.status === "PENDING" || a.status === "UNKNOWN") {
    return `Awaiting provider confirmation — ref ${a.reference}`;
  }
  if (a.status === "SUCCEEDED") return "Confirmed by the provider";
  return "Failed — the provider confirmed no money moved";
}

export function PaymentStatus({ status }: { status: PaymentStatusData }) {
  const a = status.current_attempt;
  if (!a) return <p className="text-sm text-slate-600">No payment has been requested yet.</p>;
  return (
    <div className="text-sm" data-testid="payment-status">
      <p>
        {KIND[a.kind]} of <Money amount={a.amount_vnd} /> via {PROVIDER[a.provider]}
      </p>
      <p className={a.status === "FAILED" ? "text-red-700" : "font-medium"}>{paymentText(status)}</p>
      {a.status === "UNKNOWN" && (
        <p className="text-xs text-slate-500">
          The provider has not answered yet. Nothing is assumed; the result is reconciled with
          the provider.
        </p>
      )}
    </div>
  );
}
