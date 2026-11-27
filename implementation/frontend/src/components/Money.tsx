const formatter = new Intl.NumberFormat("vi-VN", { style: "currency", currency: "VND" });

/** Formats whole VND amounts. A non-integer would be a contract violation, shown as such. */
export function formatVnd(amount: number): string {
  if (!Number.isSafeInteger(amount)) return "invalid amount";
  return formatter.format(amount);
}

export function Money({ amount }: { amount: number }) {
  return <span className="tabular-nums">{formatVnd(amount)}</span>;
}
