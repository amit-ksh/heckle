"use client";

import Link from "next/link";
import { Badge, Button, Frame, Icon } from "@heckle/ui";
import { CONTACT_EMAIL, PLANS, PLAN_ORDER, type Plan } from "@/lib/billing/plans";
import "./billing.css";

const contactHref = (plan: string) => `mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent(`Upgrade to ${plan}`)}`;

/**
 * The three plans as a static table built from local data. There is no checkout: upgrades go through "Contact us".
 * Signed out it links to sign-up; inside the app the workspace's own plan reads "Current plan".
 */
export function PricingTable({ current, signedOut = false }: { current?: Plan; signedOut?: boolean }) {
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
                ) : isCurrent ? (
                  <Button variant="secondary" disabled aria-label={`${p.name} is your current plan`}>
                    Current plan
                  </Button>
                ) : (
                  <Button as="a" href={contactHref(p.name)} variant={upgrade ? "primary" : "secondary"} aria-label={`Contact us about ${p.name}`}>
                    Contact us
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
