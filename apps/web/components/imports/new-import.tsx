"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { Button, Eyebrow, Frame, TranscriptTurn } from "@heckle/ui";
import { TextAreaField } from "@/components/agents/controls";
import { PageHeader } from "@/components/shell/page-header";
import { QueryState } from "@/components/shell/query-state";
import { ApiError } from "@/lib/api/client";
import { useCreateCallImport, useGetAgent } from "@/lib/api/hooks";
import { usePermissions } from "@/lib/auth/permissions";
import { parseTranscript } from "@/lib/imports/parse";
import { clock } from "@/components/runs/format";
import "@/components/agents/agents.css";
import "@/components/settings/settings-sections.css";

const EXAMPLE = `Caller: Hi, I'd like to book a cleaning for Tuesday at 4 PM.
Agent: Sure. Can I take a phone number for the booking?
Caller: It's 415 555 0188, and my email is sam@example.com.
Agent: Thanks. You're booked for Tuesday at 3 PM. I've texted you the confirmation.`;

/** /agents/[id]/imports/new: paste a transcript, check how it was read, and import it. */
export function NewImport({ agentId }: { agentId: string }) {
  const agent = useGetAgent(agentId);
  return <QueryState query={agent}>{(a) => <Form agentId={agentId} agentName={a.name} />}</QueryState>;
}

function Form({ agentId, agentName }: { agentId: string; agentName: string }) {
  const router = useRouter();
  const create = useCreateCallImport(agentId);
  const { can, why } = usePermissions();
  const [raw, setRaw] = useState("");
  const [touched, setTouched] = useState(false);
  const parsed = useMemo(() => parseTranscript(raw), [raw]);
  const empty = raw.trim() === "";
  const error = (touched && empty ? "Paste a transcript to import." : undefined) ?? parsed.error ?? undefined;
  const apiError = create.error instanceof ApiError ? create.error.message : create.isError ? "Couldn't import the call." : undefined;

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (!parsed.turns.length || parsed.error) return;
    create.mutate({ transcript: parsed.turns }, { onSuccess: (c) => router.push(`/imports/${c.id}`) });
  }

  return (
    <>
      <PageHeader
        index="001"
        eyebrow="Import a call"
        title={`Import a call for ${agentName}`}
        description="Paste a transcript of a real call. Heckle checks what the agent said against what the caller asked for, and shows receipts."
        actions={
          <Button as={Link} href={`/agents/${agentId}`} variant="ghost">
            Back to agent
          </Button>
        }
      />
      {!can("tester") ? (
        <div className="notice" role="status">
          <p>{`Importing needs the tester role. ${why("tester")}`}</p>
        </div>
      ) : null}
      <p className="live-note">Personal data is redacted before analysis: phone numbers, emails, card numbers, and similar are replaced with placeholders before the transcript is stored or read by a model.</p>
      <form className="imp" onSubmit={submit} noValidate aria-label="Import a call">
        <div className="imp__cols">
          <div className="stack">
            <TextAreaField
              label="Transcript"
              rows={14}
              value={raw}
              onChange={(e) => setRaw(e.target.value)}
              placeholder={"Caller: Hi, I'd like to book…\nAgent: Sure, what day works?"}
              hint={'One turn per line, starting with "Caller:" or "Agent:". Or paste JSON: [{"speaker":"agent","text":"…"}].'}
              error={error}
              spellCheck={false}
            />
            <div className="row">
              <Button type="submit" variant="primary" icon="plus" loading={create.isPending} disabled={!can("tester") || !!parsed.error}>
                Import call
              </Button>
              <Button type="button" variant="ghost" onClick={() => setRaw(EXAMPLE)}>
                Use an example
              </Button>
            </div>
            {apiError ? (
              <p className="hk-field__error" role="alert">
                {apiError}
              </p>
            ) : null}
          </div>
          <Frame className="step" ticks={false}>
            <Eyebrow index="002">Preview</Eyebrow>
            <div className="imp__preview" style={{ marginTop: "var(--space-4)" }} data-testid="import-preview">
              {parsed.turns.length ? (
                <>
                  <p className="set__note" role="status">{`${parsed.turns.length} turn${parsed.turns.length === 1 ? "" : "s"} found. This is how Heckle read it, before redaction.`}</p>
                  <div className="imp__preview-list" role="list" aria-label="Parsed turns">
                    {parsed.turns.map((t, i) => (
                      <div key={i} role="listitem">
                        <TranscriptTurn speaker={t.speaker === "agent" ? "agent" : "heckler"} name={t.speaker === "agent" ? "Agent" : "Caller"} time={clock(t.start_ms ?? i * 4000)}>
                          {t.text}
                        </TranscriptTurn>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <p className="set__note">Turns appear here as you paste.</p>
              )}
            </div>
          </Frame>
        </div>
      </form>
    </>
  );
}
