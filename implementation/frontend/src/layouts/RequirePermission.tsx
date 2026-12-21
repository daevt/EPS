import type { ReactNode } from "react";
import type { Permission } from "../api/types";
import { hasPermission, useMe } from "./session";

/** Admin page guard: each Admin function needs its own permission (FR-075). */
export function RequirePermission({
  permission,
  children,
}: {
  permission: Permission;
  children: ReactNode;
}) {
  const { data: me } = useMe();
  if (!hasPermission(me, permission)) {
    return (
      <section className="p-6">
        <h1 className="text-xl font-semibold">Not available</h1>
        <p className="mt-2 text-slate-700">
          Your Admin account does not have the {permission} permission.
        </p>
      </section>
    );
  }
  return <>{children}</>;
}
