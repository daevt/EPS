import { Link } from "react-router-dom";
import type { EscrowDetail } from "../../api/types";
import { ConfirmRelease } from "../delivery/ConfirmRelease";
import { DeliveryForm } from "../delivery/DeliveryForm";
import { OpenDisputeForm } from "../disputes/OpenDisputeForm";
import { RefundPanel } from "../refunds/RefundPanel";
import { AcceptRejectTerms } from "./actions/AcceptRejectTerms";
import { CancelEscrow } from "./actions/CancelEscrow";
import { FundEscrow } from "./actions/FundEscrow";

/**
 * Renders ONLY what the server put in `allowed_actions` (plan.md §5.2). The UI never decides
 * eligibility; an empty list means there is nothing this user can do right now.
 */
export function ActionPanel({ escrow }: { escrow: EscrowDetail }) {
  const a = new Set(escrow.allowed_actions);
  const sections: JSX.Element[] = [];
  if (a.has("ACCEPT_TERMS") || a.has("REJECT_TERMS")) {
    sections.push(
      <AcceptRejectTerms key="terms" escrow={escrow} canAccept={a.has("ACCEPT_TERMS")} canReject={a.has("REJECT_TERMS")} />,
    );
  }
  if (a.has("FUND")) sections.push(<FundEscrow key="fund" escrow={escrow} />);
  if (a.has("RECORD_DELIVERY")) sections.push(<DeliveryForm key="delivery" escrow={escrow} />);
  if (a.has("CONFIRM_RELEASE")) sections.push(<ConfirmRelease key="release" escrow={escrow} />);
  if (a.has("PROPOSE_REFUND") || a.has("WITHDRAW_REFUND") || a.has("RESPOND_REFUND")) {
    sections.push(<RefundPanel key="refund" escrow={escrow} />);
  }
  if (a.has("SUBMIT_EVIDENCE")) {
    sections.push(
      <Link key="evidence" to={`/app/escrows/${escrow.id}/dispute`} className="text-indigo-700 underline">
        Add dispute evidence
      </Link>,
    );
  }
  if (a.has("OPEN_DISPUTE")) sections.push(<OpenDisputeForm key="dispute" escrow={escrow} />);
  if (a.has("CANCEL")) sections.push(<CancelEscrow key="cancel" escrow={escrow} />);

  return (
    <section aria-labelledby="actions-title" className="rounded border bg-white p-4">
      <h2 id="actions-title" className="text-lg font-semibold">
        Your actions
      </h2>
      {sections.length === 0 ? (
        <p className="mt-2 text-sm text-slate-600" data-testid="no-actions">
          There is nothing for you to do right now.
        </p>
      ) : (
        <div className="mt-3 space-y-6">{sections}</div>
      )}
    </section>
  );
}
