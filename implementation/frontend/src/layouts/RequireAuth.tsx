import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import type { Role } from "../api/types";
import { ProblemAlert } from "../components/ProblemAlert";
import { ApiError } from "../api/client";
import { homeFor, useMe } from "./session";

/**
 * Route guard: no session -> /login (remembering where the user was going); wrong role ->
 * that user's own home (an Admin never sees /app/*, a USER never sees /admin/*). The backend
 * enforces the same rules; this guard only avoids showing pages that would be refused.
 */
export function RequireAuth({ role, children }: { role: Role; children: ReactNode }) {
  const { data: me, isPending, error } = useMe();
  const location = useLocation();
  if (isPending) return <p className="p-6 text-slate-600">Loading…</p>;
  if (error) return <div className="p-6"><ProblemAlert error={error as ApiError} /></div>;
  if (!me) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (me.role !== role) return <Navigate to={homeFor(me)} replace />;
  return <>{children}</>;
}
