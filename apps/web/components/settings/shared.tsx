"use client";

import { useState } from "react";
import { Button, Icon } from "@heckle/ui";
import { ForbiddenNotice } from "@/lib/auth/permissions";
import { ApiError } from "@/lib/api/client";
import { useGetWorkspace } from "@/lib/api/hooks";
import { billingRefusal } from "@/lib/billing/refusal";
import { RefusalPrompt, FeaturePrompt, PlanBadge } from "@/components/billing/upgrade-prompt";
import { FEATURE_PLAN, normalisePlan, planAllows, type Feature } from "@/lib/billing/plans";
import "@/components/agents/agents.css";
import "./settings-sections.css";

/** Copies text to the clipboard and says so. Falls back silently when the browser refuses. */
export function CopyButton({ text, label = "Copy", what }: { text: string; label?: string; what: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      variant="secondary"
      size="s"
      icon={copied ? "check" : undefined}
      aria-label={`${label} ${what}`}
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(
          () => setCopied(true),
          () => setCopied(false),
        );
        setTimeout(() => setCopied(false), 2500);
      }}
    >
      {copied ? "Copied" : label}
    </Button>
  );
}

/** A value shown once. Monospace, selectable, with a copy button. */
export function SecretBox({ value, what, testId }: { value: string; what: string; testId: string }) {
  return (
    <div className="secret">
      <code className="secret__value hk-mono" data-testid={testId}>
        {value}
      </code>
      <CopyButton text={value} what={what} />
    </div>
  );
}

/** Whether the workspace's plan includes a feature. While the workspace loads it is neither locked nor allowed. */
export function useFeatureGate(feature: Feature) {
  const ws = useGetWorkspace();
  const plan = ws.data ? normalisePlan(ws.data.plan) : undefined;
  const locked = plan ? !planAllows(plan, feature) : false;
  /** True once the plan is known and includes the feature: the only time to ask the API for the section's data. */
  const allowed = plan !== undefined && !locked;
  return { plan, locked, allowed, role: ws.data?.role, requiredPlan: FEATURE_PLAN[feature] };
}

/** Why a section's request failed: an upgrade prompt, an "ask an admin" note, or the API's own message. */
export function SectionError({ error, label }: { error: unknown; label: string }) {
  if (billingRefusal(error)) return <RefusalPrompt error={error} />;
  const forbidden = error instanceof ApiError && error.status === 403;
  return (
    <>
      {forbidden ? <ForbiddenNotice error={error} /> : null}
      {forbidden && !(error as ApiError).details.required_role ? (
        <p className="set__note" role="alert">
          {error instanceof ApiError ? error.message : `Couldn't load ${label}.`}
        </p>
      ) : null}
      {!forbidden ? (
        <div className="notice notice--error" role="alert">
          <Icon name="alert" size={16} />
          <p>{error instanceof ApiError ? error.message : `Couldn't load ${label}.`}</p>
        </div>
      ) : null}
    </>
  );
}

/** Header strip for a plan-gated section: the plan badge when the feature isn't on the plan. */
export function GateHeader({ feature, locked, why }: { feature: Feature; locked: boolean; why: string }) {
  return locked ? (
    <>
      <div className="row">
        <PlanBadge plan={FEATURE_PLAN[feature]} />
      </div>
      <FeaturePrompt feature={feature} why={why} />
    </>
  ) : null;
}
