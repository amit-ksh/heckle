import type { Schemas } from "@/lib/api/client";

type Role = Schemas["Role"];

/** Mock mode only: which role the fake backend answers as. Persisted so a reload keeps it. */
export const MOCK_ROLE_KEY = "heckle-mock-role";
export const MOCK_ROLES: Role[] = ["admin", "tester", "viewer"];
export const MOCK_ROLE_EVENT = "heckle-mock-role";

const RANK: Record<Role, number> = { viewer: 0, tester: 1, admin: 2 };

let memory: Role = "admin";

export function getMockRole(): Role {
  try {
    const v = globalThis.localStorage?.getItem(MOCK_ROLE_KEY);
    if (v && (MOCK_ROLES as string[]).includes(v)) return v as Role;
  } catch {
    // storage blocked: fall back to memory
  }
  return memory;
}

export function setMockRole(role: Role): void {
  memory = role;
  try {
    globalThis.localStorage?.setItem(MOCK_ROLE_KEY, role);
  } catch {
    // ignore
  }
  if (typeof window !== "undefined") window.dispatchEvent(new Event(MOCK_ROLE_EVENT));
}

export function resetMockRole(): void {
  memory = "admin";
  try {
    globalThis.localStorage?.removeItem(MOCK_ROLE_KEY);
  } catch {
    // ignore
  }
}

export const roleAtLeast = (have: Role, need: Role): boolean => RANK[have] >= RANK[need];
