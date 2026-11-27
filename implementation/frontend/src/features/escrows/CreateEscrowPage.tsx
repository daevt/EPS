import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useIdempotentMutation } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import type { CreateEscrowRequest, EscrowDetail, TransactionType } from "../../api/types";
import { Field, buttonClass, inputClass } from "../../components/Field";
import { formatVnd } from "../../components/Money";
import { ProblemAlert } from "../../components/ProblemAlert";
import { fieldErrors } from "../../components/problemText";

/** B1: the signed-in user creates an escrow as Buyer. All rules are enforced by the server. */
export function CreateEscrowPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [seller, setSeller] = useState("");
  const [type, setType] = useState<TransactionType>("GOODS");
  const [amount, setAmount] = useState("");
  const [deliverable, setDeliverable] = useState("");
  const [criteria, setCriteria] = useState("");
  const create = useIdempotentMutation<EscrowDetail, CreateEscrowRequest>(
    (body, key) => api.createEscrow(body, key),
    {
      onSuccess: (escrow) => {
        qc.invalidateQueries({ queryKey: keys.escrowsAll });
        navigate(`/app/escrows/${escrow.id}`);
      },
    },
  );
  const errors = fieldErrors(create.error);
  const codeError = create.error?.problem.code;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate({
      seller_login_identifier: seller.trim(),
      transaction_type: type,
      amount_vnd: amount ? Number(amount) : 0,
      deliverable_description: deliverable,
      acceptance_criteria: criteria,
    });
  };
  return (
    <form onSubmit={submit} noValidate className="max-w-xl">
      <h1 className="mb-4 text-2xl font-semibold">New escrow</h1>
      <p className="mb-4 text-sm text-slate-600">
        You are the Buyer. The Seller must accept the terms before you can fund the escrow.
      </p>
      <ProblemAlert error={create.error} />
      <Field
        label="Seller login (email)"
        error={errors.seller_login_identifier ??
          (codeError === "UNKNOWN_SELLER" || codeError === "SELF_TRADE" || codeError === "ADMIN_PARTY"
            ? "Check the Seller login." : undefined)}
      >
        {(p) => <input {...p} type="email" className={inputClass} value={seller} onChange={(e) => setSeller(e.target.value)} />}
      </Field>
      <fieldset className="mb-4">
        <legend className="mb-1 text-sm font-medium">Transaction type</legend>
        {(["GOODS", "SERVICES"] as const).map((t) => (
          <label key={t} className="mr-6 text-sm">
            <input type="radio" name="type" value={t} checked={type === t} onChange={() => setType(t)} />{" "}
            {t === "GOODS" ? "Goods" : "Services"}
          </label>
        ))}
      </fieldset>
      <Field
        label="Amount (VND, whole number)"
        error={errors.amount_vnd ?? (codeError === "INVALID_AMOUNT" ? "Enter a whole amount greater than 0." : undefined)}
        hint={amount ? formatVnd(Number(amount)) : "Digits only."}
      >
        {(p) => (
          <input {...p} inputMode="numeric" className={inputClass} value={amount}
            onChange={(e) => setAmount(e.target.value.replace(/\D/g, "").replace(/^0+(?=\d)/, ""))} />
        )}
      </Field>
      <Field label="What will be delivered" error={errors.deliverable_description}>
        {(p) => <textarea {...p} rows={3} maxLength={4000} className={inputClass} value={deliverable} onChange={(e) => setDeliverable(e.target.value)} />}
      </Field>
      <Field label="Acceptance criteria" error={errors.acceptance_criteria}>
        {(p) => <textarea {...p} rows={3} maxLength={4000} className={inputClass} value={criteria} onChange={(e) => setCriteria(e.target.value)} />}
      </Field>
      <button type="submit" className={buttonClass} disabled={create.isPending}>
        Create escrow
      </button>
    </form>
  );
}
