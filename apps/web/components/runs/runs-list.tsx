"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { useQueries } from "@tanstack/react-query";
import { Badge, Button, LiveStatus, Tabs, Verdict } from "@heckle/ui";
import { EmptyState } from "@/components/shell/empty-state";
import { QueryState } from "@/components/shell/query-state";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { qk, useListRuns } from "@/lib/api/hooks";
import { runState } from "@/lib/api/map";
import { contradictedCount, passRate, startedLabel } from "./format";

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
  return <QueryState query={q}>{({ items }) => (items.length ? <Table runs={items} /> : <Empty />)}</QueryState>;
}

function Empty() {
  return (
    <EmptyState icon="list" title="No runs yet" body="Run a gauntlet against an agent and every call shows up here with its verdict." action={{ label: "Choose a gauntlet", href: "/gauntlets" }} />
  );
}

function Table({ runs }: { runs: S["RunSummary"][] }) {
  const router = useRouter();
  const [agent, setAgent] = useState("all");
  const [status, setStatus] = useState("all");

  // The list payload has no pass rate or claim counts, so read each run's detail (cached under qk.run).
  const details = useQueries({
    queries: runs.slice(0, 25).map((r) => ({ queryKey: qk.run(r.id), queryFn: () => unwrap(api.GET("/runs/{id}", { params: { path: { id: r.id } } })) })),
  });
  const detail = (id: string): S["Run"] | undefined => details.find((d) => d.data?.id === id)?.data;

  const gauntletIds = [...new Set(runs.map((r) => r.gauntlet_id).filter((g): g is string => !!g))];
  const gauntlets = useQueries({
    queries: gauntletIds.map((id) => ({ queryKey: qk.gauntlet(id), queryFn: () => unwrap(api.GET("/gauntlets/{id}", { params: { path: { id } } })) })),
  });
  const gName = (id: string | null) => (id ? (gauntlets.find((g) => g.data?.id === id)?.data?.name ?? "Gauntlet") : "Single scenario");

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
        <Button as={Link} href="/gauntlets" variant="primary" icon="plus" className="rl__new">
          New run
        </Button>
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
                const d = detail(r.id);
                const pr = d ? passRate(d.calls) : null;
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
                      <Link href={`/runs/${r.id}`} className="hk-link" onClick={(e) => e.stopPropagation()}>{`Run #${r.number ?? "?"}`}</Link>
                    </td>
                    <td className="hk-table__scn">{r.agent_name}</td>
                    <td>
                      <Badge tone="lime">{r.agent_version_label}</Badge>
                    </td>
                    <td className="hk-table__wrap">{gName(r.gauntlet_id)}</td>
                    <td>
                      <LiveStatus state={runState(r.status)} />
                    </td>
                    <td className="hk-mono">{pr && pr.rate != null ? `${pr.rate}%` : "—"}</td>
                    <td>
                      {d ? (
                        contradictedCount(d.calls) ? (
                          <Verdict outcome="contradicted">{contradictedCount(d.calls)}</Verdict>
                        ) : (
                          <span className="hk-mono">0</span>
                        )
                      ) : (
                        <span className="hk-mono">—</span>
                      )}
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
