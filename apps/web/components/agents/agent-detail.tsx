"use client";

import { runLabel } from "@/components/runs/format";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Badge, Button, Eyebrow, Field, Frame, LiveStatus } from "@heckle/ui";
import { ForbiddenNotice, usePermissions } from "@/lib/auth/permissions";
import { ConfirmDialog } from "@/components/gauntlets/overlay";
import { ApiError, type Schemas } from "@/lib/api/client";
import { useCreateAgentVersion, useDeleteAgent, useGetAgent, useListAgentVersions, useListGauntlets, useListRuns } from "@/lib/api/hooks";
import { runState } from "@/lib/api/map";
import { PageHeader } from "@/components/shell/page-header";
import { QueryState } from "@/components/shell/query-state";
import { ImportsList } from "@/components/imports/imports-list";
import { VersionCompare } from "@/components/locked/version-compare";
import { ChannelLabel } from "@/components/shell/channel-label";
import { agentTarget } from "@/lib/chat";
import { ChatPanel } from "./chat-panel";
import { ChatSettings } from "./chat-settings";
import { GenerateGauntlet } from "./generate-gauntlet";
import "./agents.css";

const when = (iso: string) => new Date(iso).toISOString().slice(0, 10);

function NewVersion({ agent }: { agent: Schemas["Agent"] }) {
  const [label, setLabel] = useState("");
  const [notes, setNotes] = useState("");
  const [done, setDone] = useState<string | null>(null);
  const create = useCreateAgentVersion(agent.id);
  return (
    <form
      className="stack"
      aria-label="New version"
      onSubmit={(e) => {
        e.preventDefault();
        setDone(null);
        create.mutate(
          { label: label.trim() || null, notes: notes.trim() },
          {
            onSuccess: (v) => {
              setDone(v.label);
              setLabel("");
              setNotes("");
            },
          },
        );
      }}
    >
      <div className="version-form">
        <Field label="Version label" hint="Optional. Leave empty to auto-number." value={label} onChange={(e) => setLabel(e.target.value)} placeholder="v4" />
        <Field label="What changed" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="New booking prompt" />
        <Button type="submit" variant="secondary" icon="plus" loading={create.isPending}>
          New version
        </Button>
      </div>
      {create.isError ? (
        <p className="hk-field__error" role="alert">
          {create.error instanceof ApiError ? create.error.message : "Couldn't create the version."}
        </p>
      ) : null}
      {done ? (
        <p className="live-note" role="status">
          Version {done} created.
        </p>
      ) : null}
    </form>
  );
}

/** Admin only. Confirms first; a 403 or 409 from the server is shown in plain words. */
function DeleteAgent({ agent, allowed, hint }: { agent: Schemas["Agent"]; allowed: boolean; hint: string }) {
  const router = useRouter();
  const del = useDeleteAgent();
  const [confirm, setConfirm] = useState(false);
  return (
    <>
      <Button variant="danger" icon="cross" disabled={!allowed} title={allowed ? undefined : hint} onClick={() => setConfirm(true)}>
        Delete agent
      </Button>
      {confirm ? (
        <ConfirmDialog
          danger
          title={`Delete ${agent.name}?`}
          body="This removes the agent, its versions and gauntlets. Past runs are kept in your history only if the server allows it."
          confirmLabel="Delete agent"
          onCancel={() => setConfirm(false)}
          onConfirm={() =>
            del.mutate(agent.id, {
              onSuccess: () => router.push("/agents"),
              onSettled: () => setConfirm(false),
            })
          }
        />
      ) : null}
      {del.isError ? (
        <div role="alert" style={{ flexBasis: "100%" }}>
          <ForbiddenNotice error={del.error} />
          {del.error instanceof ApiError && del.error.status !== 403 ? <p className="hk-field__error">{del.error.message}</p> : null}
        </div>
      ) : null}
    </>
  );
}

export function AgentDetail({ id }: { id: string }) {
  const agent = useGetAgent(id);
  const runs = useListRuns();

  return (
    <QueryState query={agent}>
      {(a) => {
        const agentRuns = (runs.data?.items ?? []).filter((r) => r.agent_id === a.id);
        return <Body agent={a} agentRuns={agentRuns} runs={runs} />;
      }}
    </QueryState>
  );
}

function Body({ agent: a, agentRuns, runs }: { agent: Schemas["Agent"]; agentRuns: Schemas["RunSummary"][]; runs: ReturnType<typeof useListRuns> }) {
  const gauntlets = useListGauntlets({ agentId: a.id });
  const versions = useListAgentVersions(a.id);
  const gauntletList = [...(gauntlets.data?.items ?? [])].sort((x, y) => y.created_at.localeCompare(x.created_at));
  const versionList = [...(versions.data?.items ?? [])].sort((x, y) => y.created_at.localeCompare(x.created_at));
  const latestGauntlet = gauntletList.find((g) => g.generation_status === "ready")?.id;
  const { can, why } = usePermissions();
  const mayEdit = can("tester");
  const chat = a.channel === "chat";
  // Sections are numbered in the order they appear.
  const no = chat ? { versions: "004", compare: "005", gauntlets: "006", imports: "", runs: "007" } : { versions: "002", compare: "003", gauntlets: "004", imports: "005", runs: "006" };
  return (
          <>
            <PageHeader
              index="001"
              eyebrow="Agent"
              title={a.name}
              description={a.description}
              actions={
                <>
                  <ChannelLabel channel={a.channel} />
                  <span className="hk-mono">{agentTarget(a)}</span>
                  {a.latest_version ? <Badge tone="lime">{a.latest_version.label}</Badge> : null}
                  {mayEdit ? (
                    <Button as={Link} href={latestGauntlet ? `/runs/new?gauntlet=${latestGauntlet}` : `/runs/new?agent=${a.id}`} variant="primary" arrow>
                      Start a run
                    </Button>
                  ) : null}
                  <DeleteAgent agent={a} allowed={can("admin")} hint={why("admin")} />
                </>
              }
            />
            {!a.authorisation ? (
              <div className="notice" role="status">
                <p>{chat ? "This endpoint isn't authorised for test messages yet. Finish the Authorise step before starting a run." : "This number isn't authorised for test calls yet. Finish the Authorise step before starting a run."}</p>
              </div>
            ) : (
              <p className="live-note">
                Authorised: {a.authorisation.kind === "owned" ? "owner" : `permission${a.authorisation.evidence ? ` from ${a.authorisation.evidence}` : ""}`}.
              </p>
            )}
            <div className="detail">
              {chat ? (
                <>
                  <Frame className="step" ticks={false}>
                    <Eyebrow index="002">Try it yourself</Eyebrow>
                    <div style={{ marginTop: "var(--space-4)" }}>
                      <ChatPanel agent={a} enabled={mayEdit && !!a.authorisation} why={!mayEdit ? why("tester") : undefined} />
                    </div>
                  </Frame>
                  <Frame className="step" ticks={false}>
                    <Eyebrow index="003">Chatbot settings</Eyebrow>
                    <div style={{ marginTop: "var(--space-4)" }}>
                      {mayEdit ? <ChatSettings key={`${a.chat?.url}|${a.chat?.format}|${a.chat?.model}|${a.chat?.has_auth}`} agent={a} /> : <p className="muted">Only testers and admins can change these.</p>}
                    </div>
                  </Frame>
                </>
              ) : null}
              <Frame className="step" ticks={false}>
                <Eyebrow index={no.versions}>Versions</Eyebrow>
                <div className="stack" style={{ marginTop: "var(--space-4)" }}>
                  {versions.isPending ? (
                    <p className="muted" role="status">Loading versions…</p>
                  ) : versionList.length ? (
                    <ul className="plain-list" aria-label="Versions">
                      {versionList.map((v) => (
                        <li key={v.id}>
                          <span>
                            <Badge tone={v.id === a.latest_version?.id ? "lime" : "neutral"}>{v.label}</Badge> <span className="muted">{v.notes || "No notes"}</span>
                          </span>
                          <span className="muted hk-mono">{when(v.created_at)}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted">No versions yet.</p>
                  )}
                  {mayEdit ? <NewVersion agent={a} /> : null}
                </div>
              </Frame>
              <Frame className="step" ticks={false} style={{ gridColumn: "1 / -1" }}>
                <Eyebrow index={no.compare}>Compare versions</Eyebrow>
                <div style={{ marginTop: "var(--space-4)" }}>
                  <VersionCompare agent={a} />
                </div>
              </Frame>
              <Frame className="step" ticks={false}>
                <Eyebrow index={no.gauntlets}>Gauntlets</Eyebrow>
                <div className="stack" style={{ marginTop: "var(--space-4)" }}>
                  {gauntlets.isPending ? (
                    <p className="muted" role="status">Loading gauntlets…</p>
                  ) : gauntletList.length ? (
                    <ul className="plain-list" aria-label="Gauntlets">
                      {gauntletList.map((g) => (
                        <li key={g.id}>
                          <Link href={`/gauntlets/${g.id}`}>{g.name}</Link>
                          <span className="muted">{g.scenarios.length} {g.scenarios.length === 1 ? "scenario" : "scenarios"}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted">No gauntlets for this agent yet.</p>
                  )}
                  {mayEdit ? <GenerateGauntlet agentId={a.id} variant="secondary" label="Generate a gauntlet" chat={chat} /> : null}
                </div>
              </Frame>
              {chat ? null : (
              <Frame className="step" ticks={false}>
                <Eyebrow index={no.imports}>Imported calls</Eyebrow>
                <div style={{ marginTop: "var(--space-4)" }}>
                  <ImportsList agentId={a.id} />
                </div>
              </Frame>
              )}
              <Frame className="step" ticks={false} style={{ gridColumn: "1 / -1" }}>
                <Eyebrow index={no.runs}>Recent runs</Eyebrow>
                <div style={{ marginTop: "var(--space-4)" }}>
                  {runs.isPending ? (
                    <p className="muted" role="status">Loading runs…</p>
                  ) : runs.isError ? (
                    <p className="hk-field__error" role="alert">Couldn&apos;t load runs.</p>
                  ) : agentRuns.length ? (
                    <ul className="plain-list" aria-label="Recent runs">
                      {agentRuns.map((r) => (
                        <li key={r.id}>
                          <Link href={`/runs/${r.id}`}>{runLabel(r.number)}</Link>
                          <span className="muted">Agent {r.agent_version_label}</span>
                          <LiveStatus state={runState(r.status)} />
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="muted">No runs yet. Start one to see verdicts here.</p>
                  )}
                </div>
              </Frame>
            </div>
          </>
  );
}
