"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, Eyebrow, Frame, Highlight, Severity, Tabs, TranscriptTurn, Verdict, type Outcome } from "@heckle/ui";
import { useGetCall, useListFindings } from "@/lib/api/hooks";
import type { Schemas } from "@/lib/api/client";
import { ChannelLabel } from "@/components/shell/channel-label";
import { QueryState } from "@/components/shell/query-state";
import { clock, formatMs, money, severityRank } from "@/components/runs/format";
import { Player, type MarkerLink } from "./player";
import { ReceiptCard } from "./receipt-card";
import { useToasts, Toasts } from "./toasts";
import { useQueryClient } from "@tanstack/react-query";
import { qk } from "@/lib/api/hooks";

type S = Schemas;
type TabId = "receipts" | "transcript" | "timeline" | "audio";
const NOUN = { voice: "Call", chat: "Conversation" } as const;

interface Props {
  callId: string;
  /** Receipt to open and scroll to on load. */
  initialReceiptId?: string;
  /** Right-panel variant: tighter spacing. */
  embedded?: boolean;
}

export function CallDetail({ callId, initialReceiptId, embedded }: Props) {
  const q = useGetCall(callId);
  return (
    <QueryState query={q}>{(call) => <CallBody key={call.id} call={call} initialReceiptId={initialReceiptId} embedded={embedded} />}</QueryState>
  );
}

function CallBody({ call, initialReceiptId, embedded }: { call: S["Call"]; initialReceiptId?: string; embedded?: boolean }) {
  const findings = useListFindings();
  const qc = useQueryClient();
  const { toasts, push, dismiss } = useToasts();
  const [tab, setTab] = useState<TabId>("receipts");
  const [openReceipt, setOpenReceipt] = useState<string | undefined>(initialReceiptId);
  const [focusTurn, setFocusTurn] = useState<string | undefined>();
  const [locked, setLocked] = useState<Record<string, string>>({});

  // Audio: the whole recording when the call carries one, else a receipt's signed clip, else illustrative only.
  const clipUrl = useMemo(() => call.claims.find((c) => c.receipt.snippet)?.receipt.snippet ?? null, [call.claims]);
  const snippet = useMemo(
    () => (call.audio ? { url: call.audio.url, start_ms: 0 } : clipUrl ? { url: clipUrl.url, start_ms: clipUrl.start_ms } : null),
    [call.audio, clipUrl],
  );
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const durationMs = call.duration_ms ?? Math.max(1000, ...call.turns.map((t) => t.end_ms));
  const [pos, setPos] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [seekKey, setSeekKey] = useState(0);

  useEffect(() => {
    if (!snippet) return;
    const a = new Audio(snippet.url);
    a.preload = "none";
    audioRef.current = a;
    return () => {
      a.pause();
      audioRef.current = null;
    };
  }, [snippet]);

  const audioTime = useCallback((p: number) => (p * durationMs - (snippet?.start_ms ?? 0)) / 1000, [durationMs, snippet]);

  const seekTo = useCallback(
    (p: number, remount: boolean) => {
      const v = Math.max(0, Math.min(1, p));
      setPos(v);
      if (remount) setSeekKey((k) => k + 1);
      const a = audioRef.current;
      if (a) a.currentTime = Math.max(0, audioTime(v));
    },
    [audioTime],
  );

  const onPlayingChange = useCallback((p: boolean) => {
    setPlaying(p);
    const a = audioRef.current;
    if (a) void (p ? a.play().catch(() => undefined) : a.pause());
  }, []);

  const findingFor = useCallback(
    (claim: S["Claim"]) => findings.data?.items.find((f) => f.call_id === call.id && f.receipts.some((r) => r.id === claim.receipt.id)),
    [findings.data, call.id],
  );

  const claims = useMemo(
    () =>
      [...call.claims].sort(
        (a, b) =>
          Number(b.outcome === "contradicted") - Number(a.outcome === "contradicted") ||
          severityRank(a.severity) - severityRank(b.severity) ||
          a.offset_ms - b.offset_ms,
      ),
    [call.claims],
  );

  const markers: MarkerLink[] = useMemo(
    () => [
      ...call.truth_ledger.map((t, i) => ({
        id: `truth-${i}`,
        at: t.offset_ms / durationMs,
        atMs: t.offset_ms,
        tone: "lime" as const,
        label: "Truth change",
        kind: "truth" as const,
        targetId: t.turn_id,
      })),
      ...call.claims
        .filter((c) => c.outcome !== "consistent")
        .map((c) => ({
          id: `claim-${c.id}`,
          at: c.offset_ms / durationMs,
          atMs: c.offset_ms,
          tone: "fail" as const,
          label: c.outcome === "contradicted" ? "Contradicted" : "Unverified",
          kind: "receipt" as const,
          targetId: c.receipt.id,
        })),
    ],
    [call.truth_ledger, call.claims, durationMs],
  );

  const scrollTo = (id: string) => requestAnimationFrame(() => document.getElementById(id)?.scrollIntoView?.({ block: "center", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }));

  const onMarker = (m: MarkerLink) => {
    if (m.kind === "receipt") {
      setTab("receipts");
      setOpenReceipt(m.targetId);
      scrollTo(`receipt-${m.targetId}`);
    } else {
      setTab("transcript");
      setFocusTurn(m.targetId);
      scrollTo(`turn-${m.targetId}`);
    }
  };

  useEffect(() => {
    if (initialReceiptId) scrollTo(`receipt-${initialReceiptId}`);
  }, [initialReceiptId]);

  const onLocked = (claim: S["Claim"]) => (test: S["LockedTest"]) => {
    setLocked((l) => ({ ...l, [claim.receipt.id]: String(test.number ?? "") }));
    void qc.invalidateQueries({ queryKey: qk.lockedTests });
    push({ text: `Locked as test #${test.number ?? ""}.`, href: "/locked", linkLabel: "Open locked tests" });
  };

  const player = (
    <Player
      durationMs={durationMs}
      progress={pos}
      playing={playing}
      seekKey={seekKey}
      markers={markers}
      hasAudio={!!snippet}
      compact={tab === "transcript"}
      onSeek={(p) => seekTo(p, false)}
      onPlayingChange={onPlayingChange}
      onMarker={onMarker}
    />
  );

  const counts = call.claim_counts;
  const chat = call.channel === "chat";
  const noun = NOUN[call.channel];
  return (
    <section className={`cd${embedded ? " cd--embedded" : ""}`} aria-label={`${noun}: ${call.scenario_title}`}>
      <header className="cd__head">
        <Eyebrow>{call.heckler_name}</Eyebrow>
        <ChannelLabel channel={call.channel} />
        {embedded ? <h2 className="cd__title">{call.scenario_title}</h2> : <h1 className="cd__title cd__title--page">{call.scenario_title}</h1>}
        <div className="cd__meta">
          {call.verdict ? <Verdict outcome={call.verdict as Outcome} /> : <Badge>{call.status.replace(/_/g, " ")}</Badge>}
          <span className="hk-mono">{`${counts.contradicted} contradicted · ${counts.unverified} unverified · ${counts.consistent} consistent`}</span>
          {embedded ? (
            <Link className="hk-link cd__open" href={`/runs/${call.run_id}/calls/${call.id}`}>
              {chat ? "Open full conversation" : "Open full call"}
            </Link>
          ) : null}
        </div>
        {call.summary ? <p className="cd__summary">{call.summary}</p> : null}
      </header>

      <Tabs
        label={`${noun} detail`}
        value={tab}
        onChange={(id) => setTab(id as TabId)}
        items={[
          { id: "receipts", label: "Receipts", count: call.claims.length },
          { id: "transcript", label: "Transcript" },
          { id: "timeline", label: "Timeline" },
          ...(chat ? [] : [{ id: "audio", label: "Audio" }]),
        ]}
      />

      <div className="cd__panel" role="tabpanel" aria-label={tab}>
        {tab === "receipts" ? (
          claims.length ? (
            <div className="cd__stack">
              {call.verdicts.length ? (
                <ul className="cd__verdicts" aria-label="Verdicts">
                  {call.verdicts.map((v) => (
                    <li key={v.id}>
                      <Verdict outcome={v.outcome as Outcome} />
                      <span className="hk-mono">{v.dimension.replace(/_/g, " ")}</span>
                      {v.severity ? <Severity level={v.severity} /> : null}
                      <span className="cd__why">{v.explanation}</span>
                    </li>
                  ))}
                </ul>
              ) : null}
              {claims.map((c) => (
                <ReceiptCard
                  key={c.id}
                  claim={c}
                  turns={call.turns}
                  finding={findingFor(c)}
                  open={openReceipt === c.receipt.id}
                  lockedId={locked[c.receipt.id]}
                  onLocked={onLocked(c)}
                  chat={chat}
                />
              ))}
            </div>
          ) : (
            <Frame bare className="cd__empty">
              <p>{call.status === "done" ? `No claims were checked in this ${noun.toLowerCase()}.` : `Receipts appear once the ${noun.toLowerCase()} has been judged.`}</p>
            </Frame>
          )
        ) : null}

        {tab === "transcript" ? (
          <div className="cd__stack">
            {chat ? null : player}
            {call.turns.length ? (
              <div className="cd__transcript" role="list" aria-label="Transcript">
                {call.turns.map((t) => (
                  <TurnRow
                    key={t.id}
                    turn={t}
                    call={call}
                    focused={focusTurn === t.id}
                    onSeek={() => {
                      seekTo(t.start_ms / durationMs, true);
                      setFocusTurn(t.id);
                    }}
                  />
                ))}
              </div>
            ) : (
              <p className="cd__muted">No transcript yet.</p>
            )}
          </div>
        ) : null}

        {tab === "timeline" ? <Timeline call={call} durationMs={durationMs} /> : null}

        {tab === "audio" && !chat ? (
          <div className="cd__stack">
            {player}
            <p className="cd__muted">Click a marker to jump to its receipt or transcript turn. Click the waveform or use the arrow keys to seek.</p>
          </div>
        ) : null}
      </div>
      <Toasts toasts={toasts} onDismiss={dismiss} />
    </section>
  );
}

/** Splits `text` so every case-insensitive occurrence of `needle` is highlighted. */
function highlighted(text: string, needle: string, tone: "fail" | "lime"): React.ReactNode {
  const i = needle ? text.toLowerCase().indexOf(needle.toLowerCase()) : -1;
  if (i < 0) return text;
  return (
    <>
      {text.slice(0, i)}
      <Highlight tone={tone}>{text.slice(i, i + needle.length)}</Highlight>
      {text.slice(i + needle.length)}
    </>
  );
}

function TurnRow({ turn, call, focused, onSeek }: { turn: S["TranscriptTurn"]; call: S["Call"]; focused: boolean; onSeek: () => void }) {
  const contradicted = call.claims.find((c) => c.turn_id === turn.id && c.outcome === "contradicted");
  const truth = call.truth_ledger.find((t) => t.turn_id === turn.id);
  const chat = call.channel === "chat";
  const note = contradicted
    ? `Contradicted: ${contradicted.reasoning}`
    : truth
      ? `truth change: ${truth.field} ${truth.before ?? "none"} → ${truth.after}`
      : undefined;
  return (
    <div
      id={`turn-${turn.id}`}
      role="listitem"
      className={`cd__turn${focused ? " is-focused" : ""}`}
    >
      <div
        {...(chat
          ? {}
          : {
              role: "button",
              tabIndex: 0,
              "aria-label": `Seek audio to ${clock(turn.start_ms)}`,
              onClick: onSeek,
              onKeyDown: (e: React.KeyboardEvent) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSeek();
                }
              },
            })}
        className="cd__turn-btn"
      >
        <TranscriptTurn
          speaker={turn.speaker}
          name={turn.speaker === "heckler" ? call.heckler_name.replace(/^The /, "") : chat ? "Chatbot" : undefined}
          time={clock(turn.start_ms)}
          flagged={!!contradicted}
          note={note}
          noteKind={contradicted ? "finding" : truth ? "truth" : undefined}
        >
          {contradicted ? highlighted(turn.text, contradicted.text, "fail") : turn.text}
        </TranscriptTurn>
      </div>
    </div>
  );
}

const ms = (v: number | null): string => (v != null ? formatMs(v) : "n/a");

function Timeline({ call, durationMs }: { call: S["Call"]; durationMs: number }) {
  const m = call.metrics;
  const chat = call.channel === "chat";
  const rows: [string, string][] = chat
    ? [
        ["Reply time p50", ms(m.latency_p50_ms)],
        ["Reply time p95", ms(m.latency_p95_ms)],
        ["Length", clock(durationMs)],
        ["Cost", call.actual_cost_cents != null ? money(call.actual_cost_cents) : "n/a"],
        ["Messages", String(call.turns.length)],
      ]
    : [
    ["Latency p50", ms(m.latency_p50_ms)],
    ["Latency p95", ms(m.latency_p95_ms)],
    [
      m.evidence_timing === "relay_events" ? "Agent latency p50 · p95 (simulated)" : "Agent latency p50 · p95",
      `${ms(m.agent_latency_p50_ms)} · ${ms(m.agent_latency_p95_ms)}`,
    ],
    ["Heckler latency p50 · p95", `${ms(m.heckler_latency_p50_ms)} · ${ms(m.heckler_latency_p95_ms)}`],
    ["Dead air (longest silence)", m.longest_silence_ms != null ? formatMs(m.longest_silence_ms) : "n/a"],
    ["Overlaps", String(m.overlap_count)],
    ["Duration", clock(durationMs)],
    ["Cost", call.actual_cost_cents != null ? money(call.actual_cost_cents) : "n/a"],
    ["Turns", String(call.turns.length)],
  ];
  const events = [
    ...call.turns.map((t) => ({ at: t.start_ms, text: `${t.speaker === "agent" ? (chat ? "Chatbot" : "Agent") : "Heckler"}: ${t.text}`, kind: "turn" })),
    ...call.truth_ledger.map((t) => ({ at: t.offset_ms, text: `Truth change: ${t.field} ${t.before ?? "none"} → ${t.after}`, kind: "truth" })),
    ...call.claims.filter((c) => c.outcome !== "consistent").map((c) => ({ at: c.offset_ms, text: `${c.outcome === "contradicted" ? "Contradicted" : "Unverified"} claim: ${c.text}`, kind: "claim" })),
  ].sort((a, b) => a.at - b.at);
  return (
    <div className="cd__stack">
      <dl className="cd__metrics">
        {rows.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd className="hk-mono">{v}</dd>
          </div>
        ))}
      </dl>
      {events.length ? (
        <ol className="cd__events" aria-label="Events">
          {events.map((e, i) => (
            <li key={i} data-kind={e.kind}>
              <span className="hk-mono">{clock(e.at)}</span>
              <span>{e.text}</span>
            </li>
          ))}
        </ol>
      ) : null}
    </div>
  );
}
