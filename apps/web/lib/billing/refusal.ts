import { ApiError } from "@/lib/api/client";
import { FEATURE_LABEL, FEATURE_PLAN, PLAN_LABEL, UPGRADE_PATH, type Feature, type Plan } from "./plans";

export interface BillingRefusal {
  code: "insufficient_credits" | "feature_required" | "real_agent_limit";
  title: string;
  body: string;
  /** Link target of the upgrade call to action. */
  href: string;
  cta: string;
  needed?: number;
  remaining?: number;
  feature?: Feature;
  requiredPlan?: Plan;
}

const num = (v: unknown): number | undefined => (typeof v === "number" && Number.isFinite(v) ? v : undefined);
const isFeature = (v: unknown): v is Feature => typeof v === "string" && v in FEATURE_PLAN;
const isPlan = (v: unknown): v is Plan => v === "free" || v === "pro" || v === "team";

/** An upgrade link from the server, only if it is a same-site path. */
const upgradeHref = (v: unknown): string => (typeof v === "string" && v.startsWith("/") && !v.startsWith("//") ? v : UPGRADE_PATH);

/** The three billing refusals (B17), in plain language. Returns null for any other error. */
export function billingRefusal(e: unknown): BillingRefusal | null {
  if (!(e instanceof ApiError)) return null;
  const href = upgradeHref(e.details.upgrade_url);
  switch (e.code) {
    case "insufficient_credits": {
      const needed = num(e.details.needed);
      const remaining = num(e.details.remaining);
      const counts = needed !== undefined && remaining !== undefined ? `This run needs ${needed} credits and you have ${remaining} left.` : "This run needs more credits than you have left.";
      return {
        code: e.code,
        title: "Not enough call credits",
        body: `${counts} One credit is one heckled minute. Run fewer calls, wait for your monthly reset, or move to a bigger plan.`,
        href,
        cta: "Get more credits",
        needed,
        remaining,
      };
    }
    case "feature_required": {
      const feature = isFeature(e.details.feature) ? e.details.feature : undefined;
      const requiredPlan = isPlan(e.details.required_plan) ? e.details.required_plan : feature ? FEATURE_PLAN[feature] : undefined;
      const what = feature ? FEATURE_LABEL[feature] : "This feature";
      return {
        code: e.code,
        title: `${what} needs ${requiredPlan ? PLAN_LABEL[requiredPlan] : "a paid plan"}`,
        body: `${what} ${requiredPlan ? `is part of the ${PLAN_LABEL[requiredPlan]} plan` : "is not on your plan"}. Upgrade to turn it on for this workspace.`,
        href,
        cta: requiredPlan ? `Upgrade to ${PLAN_LABEL[requiredPlan]}` : "See plans",
        feature,
        requiredPlan,
      };
    }
    case "real_agent_limit": {
      const limit = num(e.details.limit) ?? 1;
      return {
        code: e.code,
        title: "Real agent limit reached",
        body: `The Free plan allows ${limit} authorised real agent${limit === 1 ? "" : "s"}. Upgrade to authorise more numbers, or keep testing the one you have.`,
        href,
        cta: "Upgrade for more agents",
      };
    }
    default:
      return null;
  }
}
