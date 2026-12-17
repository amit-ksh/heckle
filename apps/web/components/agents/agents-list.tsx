"use client";

import Link from "next/link";
import { Badge, Button, LiveStatus } from "@heckle/ui";
import { usePermissions } from "@/lib/auth/permissions";
import { useListAgents } from "@/lib/api/hooks";
import { runState } from "@/lib/api/map";
import { agentTarget } from "@/lib/chat";
import { ChannelLabel } from "@/components/shell/channel-label";
import { EmptyState } from "@/components/shell/empty-state";
import { QueryState } from "@/components/shell/query-state";
import "./agents.css";

/** Hidden from viewers, who can't create agents. */
export function AddAgentButton() {
  const { can } = usePermissions();
  if (!can("tester")) return null;
  return (
    <Button as={Link} href="/agents/new" variant="primary" icon="plus">
      Add an agent
    </Button>
  );
}

export function AgentsList() {
  const agents = useListAgents();
  const { can } = usePermissions();
  return (
    <QueryState query={agents}>
      {({ items }) =>
        items.length === 0 ? (
          <EmptyState icon="phone" title="No agents yet" body="Add the voice agent or chatbot you want heckled, and what it should do." action={{ label: "Add an agent", href: "/agents/new" }} />
        ) : (
          <ul className="agents-list" aria-label="Agents">
            {items.map((a) => {
              const last = a.last_run;
              return (
                <li key={a.id} className="agent-row">
                  <div style={{ minWidth: 0 }}>
                    <h2 className="agent-row__name">
                      <Link href={`/agents/${a.id}`}>{a.name}</Link>
                    </h2>
                    <p className="agent-row__desc">{a.description}</p>
                  </div>
                  <span className="agent-row__target">
                    <ChannelLabel channel={a.channel} />
                    <span className="hk-mono">{agentTarget(a)}</span>
                  </span>
                  <span>{a.latest_version ? <Badge tone="lime">{a.latest_version.label}</Badge> : <Badge>No version</Badge>}</span>
                  <span aria-label="Latest run">{last ? (
                      <Link href={`/runs/${last.id}`} className="agent-row__last">
                        <LiveStatus state={runState(last.status)}>{last.pass_rate != null ? `${Math.round(last.pass_rate * 100)}% pass` : "No verdicts yet"}</LiveStatus>
                      </Link>
                    ) : (
                      <span className="muted">No runs yet</span>
                    )}</span>
                  <div className="agent-row__actions">
                    <Button as={Link} href={`/agents/${a.id}`} variant="secondary" size="s">
                      Open
                    </Button>
                    {can("tester") ? (
                      <Button as={Link} href={`/runs/new?agent=${a.id}`} variant="primary" size="s">
                        Start a run
                      </Button>
                    ) : null}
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
