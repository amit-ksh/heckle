"use client";

import { useState } from "react";
import { Button, Eyebrow, HecklerCard } from "@heckle/ui";
import type { Schemas } from "@/lib/api/client";
import { useListHecklers } from "@/lib/api/hooks";
import { EmptyState } from "@/components/shell/empty-state";
import { QueryState } from "@/components/shell/query-state";
import { Drawer } from "./overlay";
import "../agents/agents.css";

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

export function HecklersLibrary() {
  const q = useListHecklers();
  const [open, setOpen] = useState<Heckler | null>(null);
  return (
    <QueryState query={q}>
      {({ items }) =>
        items.length === 0 ? (
          <EmptyState icon="users" title="No hecklers yet" body="Hecklers are the callers that interrupt, change their minds and push back." />
        ) : (
          <>
            <ul className="cards cards--3" aria-label="Hecklers">
              {items.map((h, i) => (
                <li key={h.id} style={{ flexDirection: "column", gap: "var(--space-2)" }}>
                  <HecklerCard index={idx(i)} seed={i + 2} name={h.name} attitude={h.attitude} traits={hecklerChips(h)} tests={h.what_it_tests} />
                  <Button variant="secondary" size="s" iconRight="chevron" aria-label={`Details for ${h.name}`} onClick={() => setOpen(h)} style={{ flex: "none", alignSelf: "flex-start" }}>
                    Details
                  </Button>
                </li>
              ))}
            </ul>
            {open ? (
              <Drawer label={`${open.name} details`} onClose={() => setOpen(null)}>
                <Eyebrow>{open.is_library ? "Library heckler" : "Custom heckler"}</Eyebrow>
                <h3>{open.name}</h3>
                <p className="lede">{open.attitude}</p>
                <section>
                  <h4>What it tests</h4>
                  <p style={{ margin: 0 }}>{open.what_it_tests}</p>
                </section>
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
