"use client";

import { runLabel } from "@/components/runs/format";
import { useState } from "react";
import { Badge, Verdict, type Outcome } from "@heckle/ui";
import { SelectField } from "@/components/agents/controls";
import type { Schemas } from "@/lib/api/client";
import { useGetRun, useListRuns } from "@/lib/api/hooks";
import { useVersionOptions } from "./use-versions";
import "./locked.css";

type S = Schemas;

type Cell = { outcome: Outcome | null; label: string };

function cell(call: S["CallSummary"] | undefined): Cell {
  if (!call) return { outcome: null, label: "Not run" };
  if (call.verdict === "pass") return { outcome: "pass", label: "Pass" };
  if (call.verdict === "fail") return { outcome: "fail", label: "Fail" };
  if (call.verdict === "inconclusive") return { outcome: "inconclusive", label: "Inconclusive" };
  // Connection problems carry no verdict: they are never shown as a failure.
  if (call.status === "no_answer") return { outcome: "no-answer", label: "Not answered" };
  if (call.status === "couldnt_connect" || call.status === "timed_out" || call.status === "interrupted_by_infra") return { outcome: "couldnt-connect", label: "Couldn't connect" };
  return { outcome: null, label: "No verdict yet" };
}

/** pass/fail delta between two cells; anything without a verdict on either side can't be compared. */
export function delta(from: Cell, to: Cell): "Fixed" | "Regressed" | "No change" | "Not comparable" {
  const judged = (c: Cell) => c.outcome === "pass" || c.outcome === "fail";
  if (!judged(from) || !judged(to)) return "Not comparable";
  if (from.outcome === to.outcome) return "No change";
  return to.outcome === "pass" ? "Fixed" : "Regressed";
}

/**
 * Per-scenario pass/fail between two versions, from each version's latest run. The contract has no
 * aggregate for this, so it is derived from the run list and the two runs.
 */
export function VersionCompare({ agent }: { agent: S["Agent"] }) {
  const { options } = useVersionOptions();
  const versions = options.filter((o) => o.agentId === agent.id);
  const runs = useListRuns();
  const [fromChoice, setFrom] = useState("");
  const [toChoice, setTo] = useState("");
  const fromId = fromChoice || versions[1]?.id || "";
  const toId = toChoice || versions[0]?.id || "";

  const latestRun = (versionId: string) =>
    (runs.data?.items ?? [])
      .filter((r) => r.agent_version_id === versionId && r.status !== "queued" && r.status !== "cancelled")
      .sort((a, b) => b.created_at.localeCompare(a.created_at) || (b.number ?? 0) - (a.number ?? 0))[0];
  const fromRun = latestRun(fromId);
  const toRun = latestRun(toId);
  const from = useGetRun(fromRun?.id);
  const to = useGetRun(toRun?.id);

  if (versions.length < 2) return <p className="muted">Create a second version and run it to compare versions.</p>;

  const label = (id: string) => versions.find((v) => v.id === id)?.label ?? "?";
  const calls = [...(from.data?.calls ?? []), ...(to.data?.calls ?? [])];
  const scenarios = [...new Map(calls.map((c) => [c.scenario_id, c.scenario_title])).entries()];
  const loading = (!!fromRun && from.isPending) || (!!toRun && to.isPending);

  return (
    <div className="vc" data-testid="version-compare">
      <div className="vc__pick">
        <SelectField label="From version" value={fromId} onChange={(e) => setFrom(e.target.value)}>
          {versions.map((v) => (
            <option key={v.id} value={v.id}>
              {v.label}
            </option>
          ))}
        </SelectField>
        <SelectField label="To version" value={toId} onChange={(e) => setTo(e.target.value)}>
          {versions.map((v) => (
            <option key={v.id} value={v.id}>
              {v.label}
            </option>
          ))}
        </SelectField>
      </div>
      {fromId === toId ? (
        <p className="muted" role="status">
          Pick two different versions to compare.
        </p>
      ) : !fromRun || !toRun ? (
        <p className="muted" role="status">
          {`${!fromRun ? label(fromId) : label(toId)} has no finished run yet, so there is nothing to compare.`}
        </p>
      ) : loading ? (
        <p className="muted" role="status">
          Loading both runs…
        </p>
      ) : (
        <table className="vc__table" aria-label={`Scenario results, ${label(fromId)} to ${label(toId)}`}>
          <thead>
            <tr>
              <th scope="col">Scenario</th>
              <th scope="col">{`${label(fromId)} · ${runLabel(fromRun.number).toLowerCase()}`}</th>
              <th scope="col">{`${label(toId)} · ${runLabel(toRun.number).toLowerCase()}`}</th>
              <th scope="col">Change</th>
            </tr>
          </thead>
          <tbody>
            {scenarios.map(([sid, title]) => {
              const a = cell(from.data?.calls.find((c) => c.scenario_id === sid));
              const b = cell(to.data?.calls.find((c) => c.scenario_id === sid));
              const d = delta(a, b);
              return (
                <tr key={sid}>
                  <td>{title}</td>
                  <td>{a.outcome ? <Verdict outcome={a.outcome}>{a.label}</Verdict> : <span className="muted">{a.label}</span>}</td>
                  <td>{b.outcome ? <Verdict outcome={b.outcome}>{b.label}</Verdict> : <span className="muted">{b.label}</span>}</td>
                  <td>
                    <Badge tone={d === "Fixed" ? "lime" : d === "Regressed" ? "fail" : "neutral"}>{d}</Badge>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}
