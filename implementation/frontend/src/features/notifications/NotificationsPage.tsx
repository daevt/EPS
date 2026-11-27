import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import { ProblemAlert } from "../../components/ProblemAlert";
import { useNotifications } from "./NotificationBell";

export function NotificationsPage() {
  const qc = useQueryClient();
  const { data, isPending, error } = useNotifications();
  const markRead = useMutation<void, ApiError, string>({
    mutationFn: (id) => api.markRead(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.notifications }),
  });
  return (
    <section>
      <h1 className="text-2xl font-semibold">Notifications</h1>
      <ProblemAlert error={(error as ApiError) ?? markRead.error} />
      {isPending && <p className="mt-4 text-slate-600">Loading…</p>}
      {data?.length === 0 && <p className="mt-4 text-slate-600">You have no notifications.</p>}
      <ul className="mt-4 space-y-2">
        {data?.map((n) => (
          <li
            key={n.id}
            className={`rounded border bg-white p-3 ${n.read_at ? "opacity-70" : "border-indigo-300"}`}
          >
            <p className="text-sm">{n.message}</p>
            <div className="mt-1 flex items-center gap-4 text-xs text-slate-500">
              <time dateTime={n.created_at}>{new Date(n.created_at).toLocaleString()}</time>
              {n.escrow_id && <Link to={`/app/escrows/${n.escrow_id}`}>Open escrow</Link>}
              {!n.read_at && (
                <button
                  type="button"
                  className="underline"
                  onClick={() => markRead.mutate(n.id)}
                  disabled={markRead.isPending}
                >
                  Mark as read
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
