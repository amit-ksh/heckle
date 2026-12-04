"use client";

import Link from "next/link";
import { Badge, Button, Icon } from "@heckle/ui";
import { FEATURE_LABEL, FEATURE_PLAN, PLAN_LABEL, UPGRADE_PATH, type Feature, type Plan } from "@/lib/billing/plans";
import { billingRefusal, type BillingRefusal } from "@/lib/billing/refusal";
import "./billing.css";

/** A small "Pro" or "Team" tag for a gated control. */
export function PlanBadge({ plan }: { plan: Plan }) {
  return (
    <span data-testid={`plan-badge-${plan}`}>
      <Badge tone="lime" icon="lock">
        {PLAN_LABEL[plan]}
      </Badge>
    </span>
  );
}

/** What the action needs, why, and one way forward. Used both before (plan known) and after (server refused). */
export function UpgradePrompt({ title, body, href = UPGRADE_PATH, cta, code, testId = "upgrade-prompt" }: { title: string; body: string; href?: string; cta: string; code?: string; testId?: string }) {
  return (
    <div className="upg" role="alert" data-testid={testId} data-code={code}>
      <Icon name="lock" size={20} />
      <div className="upg__text">
        <b>{title}</b>
        <p>{body}</p>
        {code ? <span className="hk-mono upg__code">{code}</span> : null}
      </div>
      <Button as={Link} href={href} variant="primary" size="s" arrow>
        {cta}
      </Button>
    </div>
  );
}

/** Shows the explanation and upgrade link for a billing refusal; renders nothing for any other error. */
export function RefusalPrompt({ error, testId }: { error: unknown; testId?: string }) {
  const r = billingRefusal(error);
  return r ? <UpgradePrompt title={r.title} body={r.body} href={r.href} cta={r.cta} code={r.code} testId={testId} /> : null;
}

/** The same prompt before the request: the plan is known to lack the feature. */
export function FeaturePrompt({ feature, why }: { feature: Feature; why: string }) {
  const plan = FEATURE_PLAN[feature];
  return <UpgradePrompt title={`${FEATURE_LABEL[feature]} needs ${PLAN_LABEL[plan]}`} body={why} cta={`Upgrade to ${PLAN_LABEL[plan]}`} code="feature_required" testId="upgrade-prompt" />;
}

export type { BillingRefusal };
