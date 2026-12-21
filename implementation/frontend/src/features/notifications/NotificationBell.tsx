import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";

export const NOTIFICATION_POLL_MS = 30_000;

export function useNotifications() {
  return useQuery({
    queryKey: keys.notifications,
    queryFn: api.notifications,
    refetchInterval: NOTIFICATION_POLL_MS,
  });
}

export function NotificationBell() {
  const { data } = useNotifications();
  const unread = data?.filter((n) => !n.read_at).length ?? 0;
  return (
    <Link to="/app/notifications" className="relative" aria-label={`Notifications, ${unread} unread`}>
      <span aria-hidden="true">Notifications</span>
      {unread > 0 && (
        <span
          aria-hidden="true"
          className="ml-1 rounded-full bg-red-600 px-1.5 py-0.5 text-xs text-white"
          data-testid="unread-count"
        >
          {unread}
        </span>
      )}
    </Link>
  );
}
