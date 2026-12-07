import type { Schemas } from "@/lib/api/client";

type AlertEvent = Schemas["AlertEvent"];
type AlertKind = Schemas["AlertKind"];

/** Every alert event the contract defines, in display order, with the words the app uses for each. */
export const ALERT_EVENTS: AlertEvent[] = ["run.failed", "locked_test.regressed", "ci_check.failed", "credits.low"];

export const ALERT_EVENT_LABEL: Record<AlertEvent, string> = {
  "run.failed": "A run has a failed call",
  "locked_test.regressed": "A locked test regressed",
  "ci_check.failed": "A CI check failed",
  "credits.low": "Call credits are running low",
};

export const ALERT_KINDS: AlertKind[] = ["slack", "webhook"];
export const ALERT_KIND_LABEL: Record<AlertKind, string> = { slack: "Slack webhook", webhook: "Generic webhook" };
