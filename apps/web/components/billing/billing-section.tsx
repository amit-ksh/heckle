"use client";

import { Badge, Skeleton } from "@heckle/ui";
import { useGetWorkspace, useGetWorkspaceUsage } from "@/lib/api/hooks";
import { FEATURE_LABEL, FEATURE_PLAN, PLAN_LABEL, normalisePlan, planAllows, type Feature } from "@/lib/billing/plans";
import { PricingTable } from "./pricing-table";
import { PlanBadge } from "./upgrade-prompt";
import { UsageMeter } from "./usage-meter";
import "./billing.css";

const FEATURES = Object.keys(FEATURE_PLAN) as Feature[];

function Spend() {
  const q = useGetWorkspaceUsage();
  if (q.isPending) return <Skeleton height={72} />;
  if (q.isError) return null;
  const days = q.data.spend_per_day;
  const max = Math.max(1, ...days.map((d) => d.spend_cents));
  const total = days.reduce((n, d) => n + d.spend_cents, 0);
  return (
    <>
      <ul className="bill__spend" aria-label="Spend per day">
        {days.map((d) => (
          <li key={d.date} title={`${d.date}: $${(d.spend_cents / 100).toFixed(2)}`}>
            <i style={{ height: `${Math.round((d.spend_cents / max) * 100)}%` }} />
          </li>
        ))}
      </ul>
      <div className="bill__days hk-mono" aria-hidden="true">
        <span>{days[0]?.date.slice(5)}</span>
        <span>{days[days.length - 1]?.date.slice(5)}</span>
      </div>
      <p className="um__note">{`Spent $${(total / 100).toFixed(2)} on calls in the last ${days.length} days.`}</p>
    </>
  );
}

/** Settings → Billing: current plan, credits, what the plan includes, and the pricing table. */
export function BillingSection() {
  const ws = useGetWorkspace();
  const plan = ws.data ? normalisePlan(ws.data.plan) : undefined;
  return (
    <div className="bill" id="billing-body">
      <div className="bill__cols">
        <div>
          <h3 className="set__sub">Current plan</h3>
          {plan ? (
            <p className="set__name" data-testid="billing-plan">
              {PLAN_LABEL[plan]}
            </p>
          ) : (
            <Skeleton height={24} />
          )}
          <h3 className="set__sub">Call credits</h3>
          <UsageMeter />
          <h3 className="set__sub">Spend per day</h3>
          <Spend />
        </div>
        <div>
          <h3 className="set__sub">What your plan includes</h3>
          <ul className="bill__feats" aria-label="Plan features">
            {FEATURES.map((f) => {
              const on = plan ? planAllows(plan, f) : false;
              return (
                <li key={f} data-testid={`feature-${f}`} data-on={on}>
                  <span>{FEATURE_LABEL[f]}</span>
                  {on ? (
                    <Badge tone="pass" icon="check">
                      Included
                    </Badge>
                  ) : (
                    <PlanBadge plan={FEATURE_PLAN[f]} />
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      </div>
      <h3 className="set__sub">Change plan</h3>
      <PricingTable current={plan} />
    </div>
  );
}
