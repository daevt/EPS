import { useState } from "react";
import { api } from "../../../api/endpoints";
import type { EscrowDetail, Provider } from "../../../api/types";
import { buttonClass } from "../../../components/Field";
import { Money } from "../../../components/Money";
import { ProblemAlert } from "../../../components/ProblemAlert";
import { useEscrowAction } from "../useEscrowAction";

/**
 * B3: choose the simulated Bank or Gateway and explicitly confirm the terms. Success only
 * means the request was accepted: the escrow shows "Funding pending" until the provider
 * confirms (never "paid" here).
 */
export function FundEscrow({ escrow }: { escrow: EscrowDetail }) {
  const [provider, setProvider] = useState<Provider>("BANK");
  const [confirmed, setConfirmed] = useState(false);
  const fund = useEscrowAction(escrow.id, (p: Provider, key) => api.fund(escrow.id, p, key));
  return (
    <form onSubmit={(e) => {
      e.preventDefault();
      fund.mutate(provider);
    }}>
      <h3 className="font-medium">Fund the escrow</h3>
      <ProblemAlert error={fund.error} />
      <fieldset className="mt-2">
        <legend className="text-sm">Pay with (simulated)</legend>
        <label className="mr-6 text-sm">
          <input type="radio" name="provider" checked={provider === "BANK"} onChange={() => setProvider("BANK")} />{" "}
          Simulated Bank (your simulated account)
        </label>
        <label className="text-sm">
          <input type="radio" name="provider" checked={provider === "GATEWAY"} onChange={() => setProvider("GATEWAY")} />{" "}
          Simulated Payment Gateway
        </label>
      </fieldset>
      <label className="mt-3 block text-sm">
        <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />{" "}
        I confirm the escrow terms and the amount of <Money amount={escrow.amount_vnd} />.
      </label>
      <button type="submit" className={`${buttonClass} mt-3`} disabled={!confirmed || fund.isPending}>
        Request funding
      </button>
    </form>
  );
}
