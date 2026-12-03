"use client";

import Link from "next/link";
import { Badge, Button, LiveStatus } from "@heckle/ui";
import { useListAgents, useListRuns } from "@/lib/api/hooks";
import { runState } from "@/lib/api/map";
import { EmptyState } from "@/components/shell/empty-state";
import { QueryState } from "@/components/shell/query-state";
import "./agents.css";

export function AgentsList() {
  const agents = useListAgents();
  const runs = useListRuns();
  return (
    <QueryState query={agents}>
      {({ items }) =>
        items.length === 0 ? (
          <EmptyState icon="phone" title="No agents yet" body="Add the voice agent you want heckled: its phone number and what it should do." action={{ label: "Add an agent", href: "/agents/new" }} />
        ) : (
          <ul className="agents-list" aria-label="Agents">
            {items.map((a) => {
              const last = runs.data?.items.find((r) => r.agent_name === a.name);
              return (
                <li key={a.id} className="agent-row">
                  <div style={{ minWidth: 0 }}>
                    <h2 className="agent-row__name">
                      <Link href={`/agents/${a.id}`}>{a.name}</Link>
                    </h2>
                    <p className="agent-row__desc">{a.description}</p>
                  </div>
                  <span className="hk-mono">{a.phone_number}</span>
                  <span>{a.latest_version ? <Badge tone="lime">{a.latest_version.label}</Badge> : <Badge>No version</Badge>}</span>
                  <span aria-label="Latest run">{last ? <LiveStatus state={runState(last.status)}>{`Run #${last.number ?? "?"}`}</LiveStatus> : <span className="muted">No runs yet</span>}</span>
                  <div className="agent-row__actions">
                    <Button as={Link} href={`/agents/${a.id}`} variant="secondary" size="s">
                      Open
                    </Button>
                    <Button as={Link} href={`/runs/new?agent=${a.id}`} variant="primary" size="s">
                      Start a run
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        )
      }
    </QueryState>
  );
}
