"use client";

import Link from "next/link";
import { useState } from "react";
import { Badge, Button, Field, Receipt } from "@heckle/ui";
import { usePermissions } from "@/lib/auth/permissions";
import { useLockFinding, useUpdateFinding } from "@/lib/api/hooks";
import { ApiError, type Schemas } from "@/lib/api/client";
import { clock, idx, speakerLabel } from "@/components/runs/format";
import { categoryLabel, isSecurityCategory } from "@/lib/api/map";

type S = Schemas;

/** Receipts whose reveal animation already played this session. */
const revealed = new Set<string>();

interface Props {
  claim: S["Claim"];
  turns: S["TranscriptTurn"][];
  finding?: S["Finding"];
  open?: boolean;
  lockedId?: string;
  onLocked: (test: S["LockedTest"]) => void;
  /** A chatbot conversation: speakers read "Chatbot" and "User". */
  chat?: boolean;
}

/** One claim as a Receipt, with Not a bug (reason required) and Lock it. */
export function ReceiptCard({ claim, turns, finding, open, lockedId, onLocked, chat = false }: Props) {
  const who = (s: "agent" | "heckler" | null | undefined) => (chat ? (s === "heckler" ? "User" : "Chatbot") : speakerLabel(s));
  const turn = turns.find((t) => t.id === claim.turn_id);
  const contradicted = claim.outcome === "contradicted";
  const security = isSecurityCategory(claim.type);
  // Decided once per mount so the reveal is never cut short by a re-render.
  const [animate] = useState(() => contradicted && !revealed.has(claim.receipt.id));
  useState(() => {
    if (contradicted) revealed.add(claim.receipt.id);
  });

  const { can } = usePermissions();
  const update = useUpdateFinding(finding?.id ?? "");
  const lock = useLockFinding();
  const [reasoning, setReasoning] = useState(false);
  const [reason, setReason] = useState("");
  const [touched, setTouched] = useState(false);

  const status = update.data?.status ?? finding?.status;
  const notABug = status === "not_a_bug";
  const resolution = update.data?.resolution_reason ?? finding?.resolution_reason;

  const evidence = claim.receipt.evidence.map((e) => {
    const t = turns.find((x) => x.id === e.turn_id);
    return { time: clock(e.offset_ms), who: who(e.speaker ?? t?.speaker), text: e.quote };
  });

  function submitNotABug() {
    setTouched(true);
    if (!finding || !reason.trim()) return;
    update.mutate({ status: "not_a_bug", reason: reason.trim() }, { onSuccess: () => setReasoning(false) });
  }

  function doLock() {
    if (!finding) return;
    lock.mutate(finding.id, { onSuccess: onLocked });
  }

  const actions = (
    <>
      <span className="hk-mono">{claim.receipt.validated ? "Validated" : "Not validated"}</span>
      {contradicted && finding && can("tester") ? (
        <div className="hk-row rc-actions">
          {notABug ? (
            <Badge>Not a bug</Badge>
          ) : (
            <Button size="s" variant="ghost" onClick={() => setReasoning((v) => !v)} aria-expanded={reasoning}>
              Not a bug
            </Button>
          )}
          {lockedId ? (
            <Button as={Link} href="/locked" size="s" variant="secondary" icon="lock">
              {`Locked test #${lockedId}`}
            </Button>
          ) : (
            <Button size="s" variant="primary" icon="lock" loading={lock.isPending} disabled={notABug} onClick={doLock}>
              Lock it
            </Button>
          )}
        </div>
      ) : null}
    </>
  );

  return (
    <div id={`receipt-${claim.receipt.id}`} className={`rc${open ? " is-open" : ""}`} data-testid="receipt" data-category={claim.type}>
      <Receipt
        index={claim.receipt.number != null ? idx(claim.receipt.number) : undefined}
        outcome={claim.outcome}
        eyebrow={security ? `Receipt · ${categoryLabel(claim.type)}` : undefined}
        severity={claim.severity ?? undefined}
        animate={animate}
        claim={claim.text}
        speaker={who(turn?.speaker)}
        speakerIcon={chat ? "chat" : "mic"}
        time={clock(claim.offset_ms)}
        reason={claim.reasoning}
        evidence={evidence}
        actions={actions}
      />
      {claim.summary && claim.summary !== claim.text ? <p className="rc-summary">{claim.summary}</p> : null}
      {notABug && resolution ? <p className="rc-note hk-mono">{`Marked not a bug: ${resolution}`}</p> : null}
      {reasoning && !notABug ? (
        <form
          className="rc-reason"
          onSubmit={(e) => {
            e.preventDefault();
            submitNotABug();
          }}
        >
          <Field
            label="Why isn't this a bug?"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder={`e.g. The ${chat ? "user" : "caller"} really did ask for 3 PM`}
            error={touched && !reason.trim() ? "A reason is required." : undefined}
          />
          <div className="hk-row">
            <Button type="submit" size="s" variant="primary" loading={update.isPending}>
              Mark as not a bug
            </Button>
            <Button type="button" size="s" variant="ghost" onClick={() => setReasoning(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : null}
      {update.isError || lock.isError ? (
        <p className="rc-note rc-note--error" role="alert">
          {((update.error ?? lock.error) as ApiError | null)?.message ?? "That didn't save. Try again."}
        </p>
      ) : null}
    </div>
  );
}
