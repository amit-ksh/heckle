"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Badge, Button, LiveStatus, StatTile, Tabs, Verdict } from "@heckle/ui";
import { usePermissions } from "@/lib/auth/permissions";
import { EmptyState } from "@/components/shell/empty-state";
import { QueryState } from "@/components/shell/query-state";
import type { Schemas } from "@/lib/api/client";
import { useGetWorkspaceStats, useListGauntlets, useListRuns } from "@/lib/api/hooks";
import { runState } from "@/lib/api/map";
import { ChannelLabel } from "@/components/shell/channel-label";
import { runLabel, startedLabel } from "./format";

type S = Schemas;

const STATUS_TABS = [
  { id: "all", label: "All" },
  { id: "active", label: "Active" },
  { id: "done", label: "Done" },
  { id: "cancelled", label: "Cancelled" },
];
const ACTIVE = new Set(["queued", "running", "judging"]);

export function RunsList() {
  const q = useListRuns();
  return (
    <>
      <WorkspaceTiles />
      <QueryState query={q}>{({ items }) => (items.length ? <Table runs={items} /> : <Empty />)}</QueryState>
    </>
  );
}

/**
 * Workspace-wide numbers from GET /workspace/stats. The tile is always rendered, with a dash until
 * the numbers arrive: if it only appeared once loaded, it pushed the runs table down mid-click and
 * a click aimed at a row landed on empty space (the old flaky "list shows the run and opens it").
 */
function WorkspaceTiles() {
  const stats = useGetWorkspaceStats();
  const value = stats.data?.fixes_verified;
  return (
    <div className="stats rl__tiles" aria-label="Workspace stats">
      <StatTile
        label="Fixes verified (7 days)"
        index="001"
        value={value ?? "—"}
        countUp={value != null}
        tone="lime"
        delta="Locked failures now passing"
      />
    </div>
  );
}

function Empty() {
  return (
    <EmptyState icon="list" title="No runs yet" body="Run a gauntlet against an agent and every call shows up here with its verdict." action={{ label: "Choose a gauntlet", href: "/gauntlets" }} />
  );
}

function Table({ runs }: { runs: S["RunSummary"][] }) {
  const router = useRouter();
  const [agent, setAgent] = useState("all");
  const { can } = usePermissions();
  const [status, setStatus] = useState("all");

  const gauntlets = useListGauntlets();
  const gName = (id: string | null) => (id ? (gauntlets.data?.items.find((g) => g.id === id)?.name ?? "Gauntlet") : "Single scenario");

  const agents = useMemo(() => [...new Set(runs.map((r) => r.agent_name))], [runs]);
  const shown = runs.filter(
    (r) => (agent === "all" || r.agent_name === agent) && (status === "all" || (status === "active" ? ACTIVE.has(r.status) : r.status === status)),
  );

  return (
    <div className="rl">
      <div className="rl__filters">
        <Tabs label="Filter by status" items={STATUS_TABS} value={status} onChange={setStatus} />
        {agents.length > 1 ? (
          <label className="rl__agent">
            <span className="hk-field__label">Agent</span>
            <select className="hk-input" value={agent} onChange={(e) => setAgent(e.target.value)}>
              <option value="all">All agents</option>
              {agents.map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {can("tester") ? (
          <Button as={Link} href="/gauntlets" variant="primary" icon="plus" className="rl__new">
            New run
          </Button>
        ) : null}
      </div>
      {shown.length === 0 ? (
        <p className="rv__none" role="status">
          No runs match these filters.
        </p>
      ) : (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                {["Run", "Agent", "Version", "Gauntlet", "Status", "Pass rate", "Contradicted", "Started"].map((c) => (
                  <th key={c} scope="col">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => {
                const go = () => router.push(`/runs/${r.id}`);
                return (
                  <tr
                    key={r.id}
                    tabIndex={0}
                    onClick={go}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") go();
                    }}
                  >
                    <td className="hk-table__num">
                      <Link href={`/runs/${r.id}`} className="hk-link" onClick={(e) => e.stopPropagation()}>{runLabel(r.number)}</Link>
                    </td>
                    <td className="hk-table__scn">
                      {r.agent_name} <ChannelLabel channel={r.channel} />
                    </td>
                    <td>
                      <Badge tone="lime">{r.agent_version_label}</Badge>
                    </td>
                    <td className="hk-table__wrap">{gName(r.gauntlet_id)}</td>
                    <td>
                      <LiveStatus state={runState(r.status)} />
                    </td>
                    <td className="hk-mono">{r.pass_rate != null ? `${Math.round(r.pass_rate * 100)}%` : "—"}</td>
                    <td>
                      {r.contradicted_count ? <Verdict outcome="contradicted">{r.contradicted_count}</Verdict> : <span className="hk-mono">0</span>}
                    </td>
                    <td className="hk-mono">{startedLabel(r.created_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
