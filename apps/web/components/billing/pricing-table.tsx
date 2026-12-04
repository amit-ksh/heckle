"use client";

import Link from "next/link";
import { PricingTable as ClerkPricingTable } from "@clerk/nextjs";
import { useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Frame, Icon } from "@heckle/ui";
import { clerkAppearance } from "@/components/auth/appearance";
import { CLERK_KEY } from "@/lib/auth/config";
import { PLANS, PLAN_ORDER, type Plan } from "@/lib/billing/plans";
import { setMockPlan } from "@/lib/mocks/plan";
import "./billing.css";

/**
 * Look-alike of Clerk's `<PricingTable>` for mock mode (the real one can't render without keys).
 * Signed out it links to sign-up; inside the app, "Switch" changes the mock plan.
 */
function MockPricingTable({ current, signedOut }: { current?: Plan; signedOut?: boolean }) {
  const qc = useQueryClient();
  return (
    <ul className="pt" aria-label="Plans" data-testid="pricing-table">
      {PLANS.map((p) => {
        const isCurrent = p.id === current;
        const upgrade = current ? PLAN_ORDER.indexOf(p.id) > PLAN_ORDER.indexOf(current) : p.id !== "free";
        return (
          <li key={p.id} className="pt__item">
            <Frame label={p.name} labelIndex={String(PLAN_ORDER.indexOf(p.id) + 1).padStart(3, "0")} tone={p.id === "pro" ? "night" : "paper"} className={`pt__card${p.id === "pro" ? " is-feature" : ""}`}>
              <div className="pt__body">
                <div className="pt__head">
                  <h3 className="pt__name">{p.name}</h3>
                  {isCurrent ? (
                    <Badge tone="pass" icon="check">
                      Current plan
                    </Badge>
                  ) : p.id === "pro" ? (
                    <Badge tone="lime">Popular</Badge>
                  ) : null}
                </div>
                <p className="pt__blurb">{p.blurb}</p>
                <p className="pt__price">
                  <span className="pt__amount">{p.price}</span>
                  <span className="pt__per">{p.priceNote}</span>
                </p>
                <dl className="pt__facts">
                  <div>
                    <dt>Call credits</dt>
                    <dd className="hk-mono">{p.credits} per month</dd>
                  </div>
                  <div>
                    <dt>Seats</dt>
                    <dd className="hk-mono">{p.seats}</dd>
                  </div>
                </dl>
                <ul className="pt__features">
                  {p.features.map((f) => (
                    <li key={f}>
                      <Icon name="check" size={14} />
                      {f}
                    </li>
                  ))}
                </ul>
                {signedOut ? (
                  <Button as={Link} href="/sign-up" variant={p.id === "pro" ? "primary" : "secondary"} arrow>
                    {p.id === "free" ? "Start free" : `Choose ${p.name}`}
                  </Button>
                ) : (
                  <Button
                    variant={upgrade ? "primary" : "secondary"}
                    disabled={isCurrent}
                    aria-label={isCurrent ? `${p.name} is your current plan` : `${upgrade ? "Upgrade" : "Switch"} to ${p.name}`}
                    onClick={() => {
                      setMockPlan(p.id);
                      void qc.invalidateQueries();
                    }}
                  >
                    {isCurrent ? "Current plan" : upgrade ? `Upgrade to ${p.name}` : `Switch to ${p.name}`}
                  </Button>
                )}
              </div>
            </Frame>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * Plans and checkout. With Clerk keys: Clerk Billing's `<PricingTable for="organization">`, styled by clerkAppearance.
 * Without keys (mock mode): a look-alike built from tokens.
 */
export function PricingTable({ current, signedOut = false }: { current?: Plan; signedOut?: boolean }) {
  // Signed out, the page wraps this in ClerkProvider (see app/(public)/pricing/page.tsx).
  if (CLERK_KEY) return <ClerkPricingTable for="organization" appearance={clerkAppearance} />;
  return <MockPricingTable current={current} signedOut={signedOut} />;
}
