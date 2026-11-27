import { NavLink, Outlet } from "react-router-dom";
import { SimulatedBanner } from "../components/SimulatedBanner";
import { NotificationBell } from "../features/notifications/NotificationBell";
import { useLogout, useMe } from "./session";

const link = ({ isActive }: { isActive: boolean }) =>
  `rounded px-3 py-1.5 text-sm ${isActive ? "bg-indigo-100 text-indigo-900" : "hover:bg-slate-100"}`;

/** Buyer/Seller workspace (role USER). */
export function WorkspaceLayout() {
  const { data: me } = useMe();
  const logout = useLogout();
  return (
    <div className="min-h-screen bg-slate-50">
      <SimulatedBanner />
      <header className="flex flex-wrap items-center justify-between gap-3 border-b bg-white px-6 py-3">
        <nav aria-label="Workspace" className="flex flex-wrap gap-1">
          <NavLink to="/app" end className={link}>
            Overview
          </NavLink>
          <NavLink to="/app/buying" className={link}>
            Buying
          </NavLink>
          <NavLink to="/app/selling" className={link}>
            Selling
          </NavLink>
          <NavLink to="/app/escrows/new" className={link}>
            New escrow
          </NavLink>
        </nav>
        <div className="flex items-center gap-4 text-sm">
          <NotificationBell />
          <span>{me?.display_name}</span>
          <button type="button" className="underline" onClick={() => logout.mutate()}>
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-5xl p-6">
        <Outlet />
      </main>
    </div>
  );
}
