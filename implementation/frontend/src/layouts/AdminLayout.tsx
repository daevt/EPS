import { Link, NavLink, Outlet } from "react-router-dom";
import type { Permission } from "../api/types";
import { SimulatedBanner } from "../components/SimulatedBanner";
import { hasPermission, useLogout, useMe } from "./session";

export const ADMIN_AREAS: { to: string; label: string; permission: Permission; text: string }[] = [
  { to: "/admin/disputes", label: "Disputes", permission: "DISPUTE_RESOLVE",
    text: "Review evidence and decide open disputes (A1)." },
  { to: "/admin/policy", label: "Policy", permission: "POLICY_MANAGE",
    text: "Evidence-required flags for GOODS and SERVICES (A2)." },
  { to: "/admin/analytics", label: "Analytics", permission: "ANALYTICS_VIEW",
    text: "Counts and simulated VND totals by state (A3)." },
  { to: "/admin/audit", label: "Audit trail", permission: "AUDIT_VIEW",
    text: "Read-only, filterable event history (A4)." },
  { to: "/admin/reconciliation", label: "Reconciliation", permission: "RECONCILE",
    text: "Query providers and retry confirmed-failed payouts (A5)." },
];

const link = ({ isActive }: { isActive: boolean }) =>
  `rounded px-3 py-1.5 text-sm ${isActive ? "bg-indigo-100 text-indigo-900" : "hover:bg-slate-100"}`;

/** Admin area (role ADMIN). Navigation shows only areas the Admin is permitted to use. */
export function AdminLayout() {
  const { data: me } = useMe();
  const logout = useLogout();
  const areas = ADMIN_AREAS.filter((a) => hasPermission(me, a.permission));
  return (
    <div className="min-h-screen bg-slate-50">
      <SimulatedBanner />
      <header className="flex flex-wrap items-center justify-between gap-3 border-b bg-white px-6 py-3">
        <nav aria-label="Admin" className="flex flex-wrap gap-1">
          <NavLink to="/admin" end className={link}>
            Admin home
          </NavLink>
          {areas.map((a) => (
            <NavLink key={a.to} to={a.to} className={link}>
              {a.label}
            </NavLink>
          ))}
        </nav>
        <div className="flex items-center gap-4 text-sm">
          <span>{me?.display_name} (Admin)</span>
          <button type="button" className="underline" onClick={() => logout.mutate()}>
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-6xl p-6">
        <Outlet />
      </main>
    </div>
  );
}

export function AdminHome() {
  const { data: me } = useMe();
  const areas = ADMIN_AREAS.filter((a) => hasPermission(me, a.permission));
  return (
    <section>
      <h1 className="text-2xl font-semibold">Admin</h1>
      {areas.length === 0 && (
        <p className="mt-4 text-slate-700">Your account has no Admin permissions yet.</p>
      )}
      <ul className="mt-4 grid gap-4 sm:grid-cols-2">
        {areas.map((a) => (
          <li key={a.to}>
            <Link to={a.to} className="block rounded border bg-white p-4 hover:border-indigo-400">
              <span className="font-medium">{a.label}</span>
              <span className="mt-1 block text-sm text-slate-600">{a.text}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
