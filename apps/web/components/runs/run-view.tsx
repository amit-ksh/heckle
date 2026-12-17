"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Badge, Button, Frame, LiveStatus, RunTable, StatTile, Tabs, type CallState, type RunRow } from "@heckle/ui";
import { usePermissions } from "@/lib/auth/permissions";
import { CallDetail } from "@/components/calls/call-detail";
import { QueryState } from "@/components/shell/query-state";
import { type Schemas } from "@/lib/api/client";
import { useRunEvents } from "@/lib/api/events";
import { useCancelRun, useCreateReportCard, useGetGauntlet, useGetRun } from "@/lib/api/hooks";
import { callState, claimsLabel, formatDuration, runState } from "@/lib/api/map";
import { formatMs, isFinished, money, startedTime } from "./format";
import { useMediaQuery } from "./use-media-query";
import { ChannelLabel } from "@/components/shell/channel-label";

type S = Schemas;
const OPEN = new Set<S["Run"]["status"]>(["queued", "running", "judging"]);

export function RunView({ id }: { id: string }) {
  const q = useGetRun(id);
  return <QueryState query={q}>{(run) => <RunBody run={run} />}</QueryState>;
}

function RunBody({ run }: { run: S["Run"] }) {
  const router = useRouter();
  const wide = useMediaQuery("(min-width: 1100px)");
  const live = OPEN.has(run.status);
  const stream = useRunEvents(run.id, { enabled: live });
  const gauntlet = useGetGauntlet(run.gauntlet_id ?? undefined);
  const cancel = useCancelRun(run.id);
  const { can } = usePermissions();
  const mayRun = can("tester");
  const [filter, setFilter] = useState("all");
  const [picked, setPicked] = useState<string | undefined>();

  const calls = run.calls;
  const chat = run.channel === "chat";
  const unit = chat ? "conversation" : "call";
  const total = calls.length;
  const finished = calls.filter(isFinished).length;
  // Run aggregates come from the API, never derived from the calls on screen.
  const rate = run.pass_rate != null ? Math.round(run.pass_rate * 100) : null;
  const passed = run.verdict_counts.pass ?? 0;
  const judged = passed + (run.verdict_counts.fail ?? 0);
  const contradicted = run.contradicted_count;
  const p50 = run.latency_p50_ms;
  const p95 = run.latency_p95_ms;

  const state: CallState = runState(run.status);
  const statusText =
    run.status === "judging"
      ? `Judging ${finished} of ${total}`
      : run.status === "running"
        ? `${chat ? "Chatting" : "Calling"} ${finished} of ${total} finished`
        : run.status === "queued"
          ? "Queued"
          : undefined;

  const visible = useMemo(
    () => calls.filter((c) => filter === "all" || c.verdict === "fail"),
    [calls, filter],
  );
  const selectedId = picked && calls.some((c) => c.id === picked) ? picked : (calls.find((c) => c.verdict === "fail") ?? calls[0])?.id;

  const rows: RunRow[] = visible.map((c) => ({
    scenario: c.scenario_title,
    heckler: c.heckler_name,
    status: callState(c.status),
    verdict: c.status === "no_answer" ? "no-answer" : c.status === "couldnt_connect" ? "couldnt-connect" : (c.verdict ?? undefined),
    claims: claimsLabel(c.claim_counts),
    length: formatDuration(c.duration_ms),
    selected: wide && c.id === selectedId,
  }));

  const failedCount = calls.filter((c) => c.verdict === "fail").length;

  return (
    <div className="rv">
      <header className="rv__top">
        <div className="rv__titles">
          <p className="rv__crumb hk-mono">
            <Link href="/runs">Runs</Link>
            {run.number != null ? ` / #${run.number}` : ""}
          </p>
          <div className="rv__titlerow">
            <h1 className="rv__title">{run.agent_name}</h1>
            <Badge tone="lime">{run.agent_version_label}</Badge>
            <ChannelLabel channel={run.channel} />
          </div>
          <div className="rv__sub">
            <LiveStatus state={state}>{statusText}</LiveStatus>
            <span className="hk-mono">
              {[
                gauntlet.data ? `Gauntlet: ${gauntlet.data.name}` : run.gauntlet_id ? "Gauntlet" : "Single scenario",
                `${total} ${total === 1 ? unit : `${unit}s`}`,
                `started ${startedTime(run.created_at)}`,
                `cost ${money(run.actual_cost_cents)} of ${money(run.budget_cents)}`,
              ].join(" · ")}
            </span>
          </div>
        </div>
        <div className="rv__actions">
          {live && mayRun ? (
            <Button variant="danger" onClick={() => cancel.mutate()} loading={cancel.isPending}>
              Cancel run
            </Button>
          ) : null}
          <ShareButton runId={run.id} />
          {mayRun ? (
            <Button as={Link} href={run.gauntlet_id ? `/runs/new?gauntlet=${run.gauntlet_id}` : "/runs/new"} variant="primary" icon="play">
              Rerun gauntlet
            </Button>
          ) : null}
        </div>
      </header>

      <p className="hk-mono live-note" role="status">
        {live
          ? stream.state === "open"
            ? `Live · ${stream.progress ? `${stream.progress.completed} of ${stream.progress.total}` : `${finished} of ${total}`} ${chat ? "conversations" : "calls"} finished`
            : stream.state === "reconnecting"
              ? "Reconnecting to the live stream…"
              : "Connecting to the live stream…"
          : run.status === "cancelled"
            ? "Run cancelled"
            : "Run finished"}
      </p>
      {cancel.isError ? (
        <p className="rc-note rc-note--error" role="alert">
          Couldn&apos;t cancel the run. Try again.
        </p>
      ) : null}

      <div className="stats">
        <StatTile
          label="Pass rate"
          index="001"
          value={rate ?? "—"}
          unit={rate != null ? "%" : undefined}
          countUp
          delta={judged ? `${passed} of ${judged} judged ${unit}s` : "Waiting for verdicts"}
          deltaTone={rate != null && rate >= 50 ? "pass" : undefined}
        />
        <StatTile
          label="Contradicted claims"
          index="002"
          value={contradicted}
          countUp
          delta={contradicted ? `${failedCount} failing ${failedCount === 1 ? unit : `${unit}s`}` : "None so far"}
          deltaTone={contradicted ? "fail" : undefined}
        />
        <StatTile
          label="Fixes verified"
          index="003"
          value={run.fixes_verified_count}
          countUp
          tone="lime"
          delta={run.fixes_verified_count ? "Locked failures now passing" : "Lock a failure, fix it, then verify"}
        />
        <StatTile
          label={chat ? "Reply time p50" : "Agent latency p50"}
          index="004"
          value={p50 == null ? "—" : p50 < 100 ? "<0.1" : Number((p50 / 1000).toFixed(1))}
          unit={p50 != null ? "s" : undefined}
          decimals={1}
          countUp={p50 == null || p50 >= 100}
          delta={p95 != null ? `${formatMs(p95)} at p95` : "No timing data yet"}
        />
      </div>

      <div className="rv__split">
        <div className="rv__calls">
          <div className="rv__panelhead">
            <h2 className="rv__h">{chat ? "Conversations" : "Calls"}</h2>
            <Tabs
              label={chat ? "Filter conversations" : "Filter calls"}
              value={filter}
              onChange={setFilter}
              items={[
                { id: "all", label: "All", count: total },
                { id: "failed", label: "Failed", count: failedCount },
              ]}
            />
          </div>
          {rows.length ? (
            <RunTable
              compact
              rows={rows}
              onSelect={(_, i) => {
                const call = visible[i];
                if (wide) setPicked(call.id);
                else router.push(`/runs/${run.id}/calls/${call.id}`);
              }}
            />
          ) : (
            <Frame bare className="empty">
              <p className="rv__none">{chat ? "No failed conversations." : "No failed calls."}</p>
            </Frame>
          )}
        </div>
        {wide && selectedId ? (
          <aside className="rv__side" aria-label={chat ? "Conversation detail" : "Call detail"}>
            <CallDetail key={selectedId} callId={selectedId} embedded />
          </aside>
        ) : null}
      </div>
    </div>
  );
}

function ShareButton({ runId }: { runId: string }) {
  const share = useCreateReportCard(runId);
  const [copied, setCopied] = useState(false);
  const url = share.data?.share_url ? new URL(share.data.share_url, window.location.origin).toString() : null;

  async function copy() {
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      setCopied(false);
    }
  }

  return (
    <>
      <Button icon="share" variant="secondary" loading={share.isPending} onClick={() => share.mutate({ visibility: "public" })}>
        Share report card
      </Button>
      {share.isError ? (
        <p className="rc-note rc-note--error" role="alert">
          Couldn&apos;t create the report card.
        </p>
      ) : null}
      {url ? (
        <div className="rv__share" role="status" data-testid="report-card">
          <span className="hk-mono rv__share-url">{url}</span>
          <Button size="s" variant="secondary" onClick={() => void copy()}>
            {copied ? "Copied" : "Copy link"}
          </Button>
        </div>
      ) : null}
    </>
  );
}
