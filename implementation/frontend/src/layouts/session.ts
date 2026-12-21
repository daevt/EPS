/** The signed-in user, from GET /auth/me (the server session is the only source of truth). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import { keys } from "../api/queryClient";
import type { Me, Permission } from "../api/types";

export async function fetchMe(): Promise<Me | null> {
  try {
    return await api.me();
  } catch (e) {
    if (e instanceof ApiError && e.problem.status === 401) return null;
    throw e;
  }
}

export function useMe() {
  return useQuery({ queryKey: keys.me, queryFn: fetchMe, staleTime: 60_000 });
}

export function homeFor(me: Me): string {
  return me.role === "ADMIN" ? "/admin" : "/app";
}

export function hasPermission(me: Me | null | undefined, permission: Permission): boolean {
  return !!me && me.role === "ADMIN" && me.permissions.includes(permission);
}

export function useLogout() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: () => api.logout(),
    onSettled: () => {
      qc.clear();
      qc.setQueryData(keys.me, null);
      navigate("/login", { replace: true });
    },
  });
}
