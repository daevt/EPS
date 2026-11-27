import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import { ProblemAlert } from "../../components/ProblemAlert";
import { useMe } from "../../layouts/session";
import { useNotifications } from "../notifications/NotificationBell";
import { EscrowTable } from "./EscrowListPage";

/** /app: escrows that need my action (non-empty allowed_actions) plus recent notifications. */
export function OverviewPage() {
  const { data: me } = useMe();
  const escrows = useQuery({ queryKey: keys.escrows({ overview: true }), queryFn: () => api.listEscrows({}) });
  const notes = useNotifications();
  const needAction = escrows.data?.items.filter((e) => e.allowed_actions.length > 0) ?? [];
  const unread = notes.data?.filter((n) => !n.read_at).slice(0, 5) ?? [];
  return (
    <section>
      <h1 className="text-2xl font-semibold">Welcome, {me?.display_name}</h1>
      {me?.payout_destination && (
        <p className="mt-1 text-sm text-slate-600">
          Simulated payout account: <span className="font-mono">{me.payout_destination}</span>
        </p>
      )}
      <h2 className="mt-6 text-lg font-semibold">Waiting for your action</h2>
      <ProblemAlert error={escrows.error as ApiError | null} />
      {escrows.isPending && <p className="text-slate-600">Loading…</p>}
      {escrows.isSuccess && needAction.length === 0 && (
        <p className="text-slate-600">Nothing needs your action right now.</p>
      )}
      {needAction.length > 0 && <EscrowTable items={needAction} />}
      <h2 className="mt-8 text-lg font-semibold">Unread notifications</h2>
      {unread.length === 0 ? (
        <p className="text-slate-600">No unread notifications.</p>
      ) : (
        <ul className="mt-2 space-y-1 text-sm">
          {unread.map((n) => (
            <li key={n.id}>{n.message}</li>
          ))}
        </ul>
      )}
      <Link to="/app/notifications" className="mt-2 inline-block text-sm underline">
        All notifications
      </Link>
    </section>
  );
}
