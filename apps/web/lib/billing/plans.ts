import type { Schemas } from "@/lib/api/client";

export type Plan = Schemas["Plan"];
export type Feature = "custom_hecklers" | "security_pack" | "roles" | "ci_gate" | "alerts";

export const PLAN_ORDER: Plan[] = ["free", "pro", "team"];
export const PLAN_LABEL: Record<Plan, string> = { free: "Free", pro: "Pro", team: "Team" };

/** The lowest plan that includes each feature (mirrors FEATURE_PLANS in apps/api/heckle/api/permissions.py). */
export const FEATURE_PLAN: Record<Feature, Plan> = {
  custom_hecklers: "pro",
  security_pack: "pro",
  roles: "team",
  ci_gate: "team",
  alerts: "team",
};

export const FEATURE_LABEL: Record<Feature, string> = {
  custom_hecklers: "Custom hecklers",
  security_pack: "The security pack",
  roles: "Roles",
  ci_gate: "The CI gate",
  alerts: "Alerts",
};

/** Days of recordings and transcripts each plan keeps (mirrors the B19 retention settings). A workspace can only go lower. */
export const PLAN_RETENTION_DAYS: Record<Plan, number> = { free: 7, pro: 30, team: 90 };

export const UPGRADE_PATH = "/pricing";

/** Where upgrade requests go until there is a checkout. A placeholder, not a monitored address. */
export const CONTACT_EMAIL = "hello@heckle.example";

export interface PlanInfo {
  id: Plan;
  name: string;
  price: string;
  priceNote: string;
  credits: string;
  seats: string;
  blurb: string;
  features: string[];
}

export const PLANS: PlanInfo[] = [
  {
    id: "free",
    name: "Free",
    price: "$0",
    priceNote: "forever",
    credits: "30 min",
    seats: "1 seat",
    blurb: "Try Heckle on one real agent.",
    features: ["Simulated agent", "1 real agent", "Public report cards"],
  },
  {
    id: "pro",
    name: "Pro",
    price: "$49",
    priceNote: "per month",
    credits: "300 min",
    seats: "1 seat",
    blurb: "For one builder who ships often.",
    features: ["Unlimited agents", "Custom hecklers", "The security pack"],
  },
  {
    id: "team",
    name: "Team",
    price: "$99",
    priceNote: "per month, plus $15 per seat",
    credits: "1,000 min",
    seats: "3+ seats, shared minutes",
    blurb: "For teams that gate releases.",
    features: ["Everything in Pro", "Roles", "The CI gate", "Alerts", "90-day retention"],
  },
];

/** Reads the plan from `getWorkspace.plan`; anything unknown counts as Free, as on the server. */
export function normalisePlan(raw: string | null | undefined): Plan {
  const p = (raw ?? "").trim().toLowerCase();
  return p === "pro" || p === "team" ? p : "free";
}

export const planAllows = (plan: Plan, feature: Feature): boolean => PLAN_ORDER.indexOf(plan) >= PLAN_ORDER.indexOf(FEATURE_PLAN[feature]);
