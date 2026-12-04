import type { Plan } from "@/lib/billing/plans";

/** Mock mode only: which plan the fake backend reports. Persisted so a reload keeps it. */
export const MOCK_PLAN_KEY = "heckle-mock-plan";
export const MOCK_PLANS: Plan[] = ["free", "pro", "team"];
export const DEFAULT_MOCK_PLAN: Plan = "pro";

let memory: Plan = DEFAULT_MOCK_PLAN;

export function getMockPlan(): Plan {
  try {
    const v = globalThis.localStorage?.getItem(MOCK_PLAN_KEY);
    if (v && (MOCK_PLANS as string[]).includes(v)) return v as Plan;
  } catch {
    // storage blocked: fall back to memory
  }
  return memory;
}

export function setMockPlan(plan: Plan): void {
  memory = plan;
  try {
    globalThis.localStorage?.setItem(MOCK_PLAN_KEY, plan);
  } catch {
    // ignore
  }
}

export function resetMockPlan(): void {
  memory = DEFAULT_MOCK_PLAN;
  try {
    globalThis.localStorage?.removeItem(MOCK_PLAN_KEY);
  } catch {
    // ignore
  }
}
