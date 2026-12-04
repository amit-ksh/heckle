"use client";

import Link from "next/link";
import { useState } from "react";
import { Button, Eyebrow, HecklerCard } from "@heckle/ui";
import { SecurityBadge } from "@/components/hecklers/shield";
import { usePermissions } from "@/lib/auth/permissions";
import { PlanBadge } from "@/components/billing/upgrade-prompt";
import { usePlan } from "@/lib/billing/use-plan";
import type { Schemas } from "@/lib/api/client";
import { useListHecklers } from "@/lib/api/hooks";
import { EmptyState } from "@/components/shell/empty-state";
import { QueryState } from "@/components/shell/query-state";
import { Drawer } from "./overlay";
import "../agents/agents.css";
import "../hecklers/hecklers.css";

type Heckler = Schemas["Heckler"];
const idx = (i: number) => String(i + 1).padStart(3, "0");

export const hecklerChips = (h: Heckler) => [h.traits.goal_style, h.traits.pace, h.traits.patience].filter(Boolean);

function traitRows(h: Heckler): [string, string][] {
  const t = h.traits;
  const rows: [string, string][] = [
    ["Goal style", t.goal_style],
    ["Pace", t.pace],
    ["Patience", t.patience],
    ["Interrupts", t.interruptions ? "Yes" : "No"],
    ["Pauses", t.pauses ? "Yes" : "No"],
  ];
  if (t.filler) rows.push(["Filler words", t.filler]);
  rows.push(["Language", "English"]);
  return rows.filter(([, v]) => v);
}

/** "New heckler": testers and admins only. */
export function NewHecklerButton() {
  const { can } = usePermissions();
  const { allows } = usePlan();
  if (!can("tester")) return null;
  return (
    <span className="gate-tag">
      {allows("custom_hecklers") ? null : <PlanBadge plan="pro" />}
      <Button as={Link} href="/hecklers/new" variant="primary" icon="plus">
        New heckler
      </Button>
    </span>
  );
}

function Section({ title, label, items, all, onOpen }: { title: string; label: string; items: Heckler[]; all: Heckler[]; onOpen: (h: Heckler) => void }) {
  if (!items.length) return null;
  return (
    <section className="hl__sec" aria-labelledby={`hl-${label}`}>
      <h2 className="hl__title" id={`hl-${label}`}>
        {title}
      </h2>
      <ul className="cards cards--3" aria-label={`${title} hecklers`}>
        {items.map((h) => (
          <li key={h.id} style={{ flexDirection: "column", gap: "var(--space-2)" }}>
            <HecklerCard index={idx(all.indexOf(h))} seed={all.indexOf(h) + 2} name={h.name} attitude={h.attitude} traits={hecklerChips(h)} tests={h.what_it_tests} />
            <div className="row" style={{ flex: "none" }}>
              <Button variant="secondary" size="s" iconRight="chevron" aria-label={`Details for ${h.name}`} onClick={() => onOpen(h)}>
                Details
              </Button>
              {h.category === "security" ? <SecurityBadge /> : null}
              {!h.is_library ? <span className="hk-mono muted">Custom</span> : null}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function HecklersLibrary() {
  const q = useListHecklers(100);
  const { can } = usePermissions();
  const [open, setOpen] = useState<Heckler | null>(null);
  return (
    <QueryState query={q}>
      {({ items }) =>
        items.length === 0 ? (
          <EmptyState icon="users" title="No hecklers yet" body="Hecklers are the callers that interrupt, change their minds and push back." />
        ) : (
          <>
            <div className="hl">
              <Section title="Behaviour" label="behaviour" items={items.filter((h) => h.category !== "security")} all={items} onOpen={setOpen} />
              <Section title="Security" label="security" items={items.filter((h) => h.category === "security")} all={items} onOpen={setOpen} />
            </div>
            {open ? (
              <Drawer label={`${open.name} details`} onClose={() => setOpen(null)}>
                <Eyebrow>{open.is_library ? "Library heckler" : "Custom heckler"}</Eyebrow>
                <div className="row">
                  <h3 style={{ margin: 0 }}>{open.name}</h3>
                  {open.category === "security" ? <SecurityBadge /> : null}
                </div>
                <p className="lede">{open.attitude}</p>
                {can("tester") ? (
                  <div className="row">
                    {open.is_library ? (
                      <Button as={Link} href={`/hecklers/new?base=${open.id}`} variant="primary" size="s" icon="plus">
                        Duplicate to customise
                      </Button>
                    ) : (
                      <Button as={Link} href={`/hecklers/${open.id}/edit`} variant="primary" size="s" icon="list">
                        Edit
                      </Button>
                    )}
                  </div>
                ) : null}
                <section>
                  <h4>What it tests</h4>
                  <p style={{ margin: 0 }}>{open.what_it_tests}</p>
                </section>
                {open.goal ? (
                  <section>
                    <h4>Goal</h4>
                    <p style={{ margin: 0 }}>{open.goal}</p>
                  </section>
                ) : null}
                <section>
                  <h4>Traits</h4>
                  <dl className="scn__fields" style={{ gridTemplateColumns: "1fr 1fr" }}>
                    {traitRows(open).map(([k, v]) => (
                      <div key={k}>
                        <dt>{k}</dt>
                        <dd>{v}</dd>
                      </div>
                    ))}
                  </dl>
                </section>
                <section>
                  <h4>Sample behaviour</h4>
                  {open.behaviour_rules.length ? (
                    <ul>
                      {open.behaviour_rules.map((r) => (
                        <li key={r.instruction}>
                          <blockquote className="quote">{r.instruction}</blockquote>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted" style={{ margin: 0 }}>No behaviour rules.</p>
                  )}
                </section>
                <p className="live-note">Hecklers use synthetic identities only.</p>
              </Drawer>
            ) : null}
          </>
        )
      }
    </QueryState>
  );
}
