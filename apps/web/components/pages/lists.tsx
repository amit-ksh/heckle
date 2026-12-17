"use client";

import { runLabel } from "@/components/runs/format";
import { useRouter } from "next/navigation";
import { Badge, HecklerCard, NumberedCard, RunTable, Severity, type RunRow } from "@heckle/ui";
import { runState } from "@/lib/api/map";
import { agentTarget } from "@/lib/chat";
import { ChannelLabel } from "@/components/shell/channel-label";
import { useListAgents, useListFindings, useListHecklers, useListRuns } from "@/lib/api/hooks";
import { EmptyState } from "@/components/shell/empty-state";
import { QueryState } from "@/components/shell/query-state";

const idx = (i: number) => String(i + 1).padStart(3, "0");

export function AgentsView() {
  const q = useListAgents();
  return (
    <QueryState query={q}>
      {({ items }) =>
        items.length === 0 ? (
          <EmptyState icon="phone" title="No agents yet" body="Add the voice agent or chatbot you want heckled, and what it should do." />
        ) : (
          <ul className="cards" aria-label="Agents">
            {items.map((a, i) => (
              <li key={a.id}>
                <NumberedCard
                  index={idx(i)}
                  eyebrow="Agent"
                  icon="phone"
                  title={a.name}
                  meta={
                    <>
                      <ChannelLabel channel={a.channel} />
                      <span className="hk-mono">{agentTarget(a)}</span>
                      {a.latest_version ? <Badge tone="lime">{a.latest_version.label}</Badge> : null}
                    </>
                  }
                >
                  {a.description}
                </NumberedCard>
              </li>
            ))}
          </ul>
        )
      }
    </QueryState>
  );
}

export function HecklersView() {
  const q = useListHecklers();
  return (
    <QueryState query={q}>
      {({ items }) =>
        items.length === 0 ? (
          <EmptyState icon="users" title="No hecklers yet" body="Hecklers are the callers that interrupt, change their minds and push back." />
        ) : (
          <ul className="cards cards--3" aria-label="Hecklers">
            {items.map((h, i) => (
              <li key={h.id}>
                <HecklerCard
                  index={idx(i)}
                  seed={i + 2}
                  name={h.name}
                  attitude={h.attitude}
                  traits={[h.traits.goal_style, h.traits.pace, h.traits.patience].filter(Boolean)}
                  tests={h.what_it_tests}
                />
              </li>
            ))}
          </ul>
        )
      }
    </QueryState>
  );
}

export function RunsView() {
  const q = useListRuns();
  const router = useRouter();
  return (
    <QueryState query={q}>
      {({ items }) =>
        items.length === 0 ? (
          <EmptyState icon="list" title="No runs yet" body="Run a gauntlet against an agent and every call and conversation shows up here with its verdict." />
        ) : (
          <RunTable
            rows={items.map(
              (r): RunRow => ({
                scenario: `${runLabel(r.number)} · ${r.agent_name}`,
                heckler: `Agent ${r.agent_version_label}`,
                status: runState(r.status),
              }),
            )}
            compact
            onSelect={(_, i) => router.push(`/runs/${items[i].id}`)}
          />
        )
      }
    </QueryState>
  );
}

export function FindingsView() {
  const q = useListFindings();
  return (
    <QueryState query={q}>
      {({ items }) =>
        items.length === 0 ? (
          <EmptyState icon="flag" title="No findings yet" body="When a call or conversation goes wrong, the failure appears here with the receipt that proves it." />
        ) : (
          <ul className="cards" aria-label="Findings">
            {items.map((f, i) => (
              <li key={f.id}>
                <NumberedCard
                  index={idx(i)}
                  eyebrow={f.category.replace(/_/g, " ")}
                  title={f.title}
                  meta={
                    <>
                      <Severity level={f.severity} />
                      <span className="hk-mono">{f.heckler_name}</span>
                    </>
                  }
                >
                  {`Expected: ${f.expected} Actual: ${f.actual}`}
                </NumberedCard>
              </li>
            ))}
          </ul>
        )
      }
    </QueryState>
  );
}
