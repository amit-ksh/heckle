"use client";

import { useGetWorkspace } from "@/lib/api/hooks";
import { planAllows, normalisePlan, type Feature, type Plan } from "./plans";

/**
 * The workspace plan, from `getWorkspace.plan` (the backend applies BILLING_DEFAULT_PLAN; the browser never
 * reads Clerk claims). While it loads, features read as allowed so the page doesn't flash; the server's
 * `feature_required` refusal is the backstop.
 */
export function usePlan(): { plan: Plan | undefined; allows: (feature: Feature) => boolean; isLoading: boolean } {
  const ws = useGetWorkspace();
  const plan = ws.data ? normalisePlan(ws.data.plan) : undefined;
  return { plan, allows: (f) => (plan ? planAllows(plan, f) : true), isLoading: ws.isPending };
}
