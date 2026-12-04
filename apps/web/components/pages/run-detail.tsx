"use client";

import { runLabel } from "@/components/runs/format";
import Link from "next/link";
import { Badge, Button, LiveStatus, RunTable, StatTile, type RunRow } from "@heckle/ui";
import { useRunEvents } from "@/lib/api/events";
import { useGetRun } from "@/lib/api/hooks";
import { callState, claimsLabel, formatDuration, runState } from "@/lib/api/map";
import { PageHeader } from "@/components/shell/page-header";
import { QueryState } from "@/components/shell/query-state";

const OPEN = new Set(["queued", "running", "judging"]);

export function RunDetail({ id }: { id: string }) {
  const q = useGetRun(id);
  const live = q.data ? OPEN.has(q.data.status) : false;
  const stream = useRunEvents(id, { enabled: live });

  return (
    <QueryState query={q}>
      {(run) => {
        const passing = run.calls.filter((c) => c.verdict === "pass").length;
        const failing = run.calls.filter((c) => c.verdict === "fail").length;
        const contradicted = run.calls.reduce((n, c) => n + c.claim_counts.contradicted, 0);
        const rows: RunRow[] = run.calls.map((c) => ({
          scenario: c.scenario_title,
          heckler: c.heckler_name,
          status: callState(c.status),
          verdict: c.verdict ?? undefined,
          claims: claimsLabel(c.claim_counts),
          length: formatDuration(c.duration_ms),
        }));
        return (
          <>
            <PageHeader
              eyebrow={runLabel(run.number)}
              title={run.agent_name}
              description={`Gauntlet run against ${run.agent_version_label}. ${run.calls.length} calls.`}
              actions={
                <>
                  <Badge tone="lime">{run.agent_version_label}</Badge>
                  <LiveStatus state={runState(run.status)} />
                  <Button as={Link} href="/runs" variant="secondary" size="m">
                    All runs
                  </Button>
                </>
              }
            />
            <p className="hk-mono live-note" role="status">
              {live
                ? stream.state === "open"
                  ? `Live${stream.progress ? ` · ${stream.progress.completed} of ${stream.progress.total} calls finished` : ""}`
                  : stream.state === "reconnecting"
                    ? "Reconnecting to the live stream…"
                    : "Connecting to the live stream…"
                : "Run finished"}
            </p>
            <div className="stats">
              <StatTile label="Calls" value={run.calls.length} index="001" />
              <StatTile label="Passing" value={passing} tone="lime" index="002" />
              <StatTile label="Failing" value={failing} index="003" />
              <StatTile label="Contradicted claims" value={contradicted} index="004" />
            </div>
            <RunTable rows={rows} />
          </>
        );
      }}
    </QueryState>
  );
}
