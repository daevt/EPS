/** Shown on every page (plan.md §5.2): nothing here moves real money. */
export function SimulatedBanner() {
  return (
    <p role="note" className="bg-amber-100 px-4 py-2 text-center text-sm text-amber-900">
      Academic simulation — no real money, bank accounts or payment providers are involved.
    </p>
  );
}
