"use client";

import Link from "next/link";
import { Badge, Button } from "@heckle/ui";
import { usePermissions } from "@/lib/auth/permissions";
import { useListAgents, useListGauntlets } from "@/lib/api/hooks";
import { EmptyState } from "@/components/shell/empty-state";
import { QueryState } from "@/components/shell/query-state";
import "../agents/agents.css";

/** Every gauntlet in the workspace, from listGauntlets. */
export function GauntletsList() {
  const q = useListGauntlets();
  const agents = useListAgents();
  const { can } = usePermissions();
  return (
    <QueryState query={q}>
      {({ items }) =>
        items.length === 0 ? (
          <EmptyState
            icon="grid"
            title="No gauntlets yet"
            body="A gauntlet is a set of scenarios, each paired with a heckler. Create an agent first, then generate one."
            action={{ label: "Go to agents", href: "/agents" }}
          />
        ) : (
          <ul className="agents-list" aria-label="Gauntlets">
            {[...items]
              .sort((a, b) => b.created_at.localeCompare(a.created_at))
              .map((g) => (
                <li key={g.id} className="agent-row">
                  <div style={{ minWidth: 0 }}>
                    <h2 className="agent-row__name">
                      <Link href={`/gauntlets/${g.id}`}>{g.name}</Link>
                    </h2>
                    <p className="agent-row__desc">{agents.data?.items.find((a) => a.id === g.agent_id)?.name ?? "Agent"}</p>
                  </div>
                  <span className="hk-mono">{`${g.scenarios.length} scenarios`}</span>
                  <span>{g.generation_status === "ready" ? <Badge tone="lime">Ready</Badge> : <Badge>{g.generation_status === "queued" ? "Generating" : "Failed"}</Badge>}</span>
                  <span />
                  <div className="agent-row__actions">
                    <Button as={Link} href={`/gauntlets/${g.id}`} variant="secondary" size="s">
                      Open
                    </Button>
                    {!can("tester") ? null : g.generation_status === "ready" ? (
                      <Button as={Link} href={`/runs/new?gauntlet=${g.id}`} variant="primary" size="s">
                        Start a run
                      </Button>
                    ) : (
                      <Button variant="primary" size="s" disabled>
                        Start a run
                      </Button>
                    )}
                  </div>
                </li>
              ))}
          </ul>
        )
      }
    </QueryState>
  );
}
