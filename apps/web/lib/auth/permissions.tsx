"use client";

import { ApiError, type Schemas } from "@/lib/api/client";
import { useGetWorkspace } from "@/lib/api/hooks";
import { roleAtLeast } from "@/lib/mocks/role";

export type Role = Schemas["Role"];

export const ROLE_LABEL: Record<Role, string> = { admin: "Admin", tester: "Tester", viewer: "Viewer" };

/**
 * The signed-in user's role in this workspace (mirrors apps/api/heckle/api/permissions.py; the server
 * still enforces it). While it is loading, actions stay available so the page doesn't flash; a wrong
 * guess is caught by the server's 403.
 */
export function usePermissions() {
  const ws = useGetWorkspace();
  const role: Role | undefined = ws.data?.role;
  /** tester: edit and run; admin: authorise, delete and manage. */
  const can = (need: Role) => (role ? roleAtLeast(role, need) : true);
  /** Tooltip for a disabled control. */
  const why = (need: Role) => `Needs the ${need} role${role ? `. You are ${role === "admin" ? "an" : "a"} ${role}.` : ""}`;
  return { role, can, why, isLoading: ws.isPending };
}

/** The role named by a 403, from `details.required_role`. */
export function requiredRole(e: unknown): Role | null {
  if (!(e instanceof ApiError) || e.status !== 403) return null;
  const r = e.details.required_role;
  return r === "admin" || r === "tester" || r === "viewer" ? r : null;
}

/** "Ask an admin" for a 403 caused by a missing role; renders nothing for any other error. */
export function ForbiddenNotice({ error }: { error: unknown }) {
  const need = requiredRole(error);
  if (!need) return null;
  return (
    <div className="notice notice--error" role="alert" data-testid="forbidden-notice">
      <p>
        <b>{need === "admin" ? "Ask an admin." : "Ask a tester or an admin."}</b> {`This needs the ${need} role.`}
      </p>
    </div>
  );
}
