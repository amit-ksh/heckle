"use client";

import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CallLoader, FixCompare, Icon, Verdict, type Outcome } from "@heckle/ui";
import { clock } from "@/components/runs/format";
import type { Schemas } from "@/lib/api/client";
import { qk, useGetCall, useGetVerification } from "@/lib/api/hooks";

type S = Schemas;

const RESULT: Record<S["VerificationResult"], "fix-verified" | "still-failing" | "new-failure"> = {
  fix_verified: "fix-verified",
  still_failing: "still-failing",
  new_failure: "new-failure",
};

export const RESULT_LABEL: Record<S["VerificationResult"], string> = {
  fix_verified: "Fix verified",
  still_failing: "Still failing",
  new_failure: "New failure",
};

/** Where the latest verification of a locked test is remembered for the list. */
export const latestVerificationKey = (lockedTestId: string) => ["locked-tests", lockedTestId, "latest-verification"] as const;

/** The contradicted moment of a receipt: its last piece of evidence, as quote and clock time. */
function moment(receipt: S["Receipt"] | null): { quote: string; time?: string } {
  const e = receipt?.evidence[receipt.evidence.length - 1];
  return e ? { quote: e.quote, time: clock(e.offset_ms) } : { quote: "No quote recorded for this side." };
}

function Compare({ v, outcome }: { v: S["Verification"]; outcome: S["VerificationResult"] }) {
  const before = moment(v.before.receipt);
  const after = moment(v.after?.receipt ?? null);
  const fixed = outcome === "fix_verified";
  const sides: { before: Outcome; after: Outcome } = { before: "contradicted", after: fixed ? "consistent" : "contradicted" };
  return (
    <div className="fx-compare" data-testid="fix-compare">
      <FixCompare
        animate
        result={RESULT[outcome]}
        before={{ version: v.before.agent_version_label, outcome: sides.before, quote: before.quote, time: before.time }}
        after={{ version: v.after?.agent_version_label, outcome: sides.after, quote: after.quote, time: after.time }}
        note={v.like_for_like === false ? "Not like for like: the run setup differs" : "Same scenario, same heckler"}
      />
    </div>
  );
}

/** Polls a verification and shows what it found. A call that never connected is never a failure. */
export function VerifyResult({ id, versionLabel, lockedTestId }: { id: string; versionLabel: string; lockedTestId: string }) {
  const qc = useQueryClient();
  // Whether to keep polling depends on the after call, which only exists once the verification has one.
  const first = useGetVerification(id);
  const afterCallId = first.data && first.data.outcome === null && first.data.after && !first.data.after.receipt ? first.data.after.call_id : undefined;
  const afterCall = useGetCall(afterCallId, { poll: true });
  const afterStatus = afterCall.data?.status;
  const neverConnected = !!afterStatus && afterStatus !== "done" && !["queued", "dialing", "in_call", "judging"].includes(afterStatus);
  const q = useGetVerification(id, { poll: !neverConnected });
  const v = q.data;
  const outcome = v?.outcome ?? null;

  useEffect(() => {
    if (!v || outcome === null) return;
    qc.setQueryData(latestVerificationKey(lockedTestId), v);
    void Promise.all([qc.invalidateQueries({ queryKey: qk.runs }), qc.invalidateQueries({ queryKey: qk.findings })]);
  }, [v, outcome, qc, lockedTestId]);

  if (q.isError) {
    return (
      <div className="fx-note fx-note--error" role="alert">
        <Icon name="alert" size={16} />
        <p>Couldn&apos;t read the verification. Try verifying again.</p>
      </div>
    );
  }

  if (outcome !== null && v) {
    const fixed = outcome === "fix_verified";
    return (
      <div className={`fx-result${fixed ? " fx-result--verified" : ""}`} data-testid="verify-result" data-outcome={outcome}>
        <div className="fx-result__head" role="status">
          <Verdict outcome={RESULT[outcome]} size="l" animate>
            {RESULT_LABEL[outcome]}
          </Verdict>
          <p className="fx-result__line">
            {fixed
              ? `The heckler no longer gets the old answer on ${versionLabel}.`
              : outcome === "still_failing"
                ? `The same failure happened again on ${versionLabel}.`
                : `A different failure showed up on ${versionLabel}.`}
          </p>
        </div>
        <Compare v={v} outcome={outcome} />
      </div>
    );
  }

  if (neverConnected) {
    return (
      <div className="fx-result" data-testid="verify-result" data-outcome="couldnt_connect">
        <div className="fx-result__head" role="status">
          <Verdict outcome="couldnt-connect" size="l">
            {afterStatus === "no_answer" ? "Not answered" : "Couldn't connect"}
          </Verdict>
          <p className="fx-result__line">The verification call never connected, so nothing was judged. That is a connection problem, not a failure of {versionLabel}. Verify again to retry.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="fx-pending" data-testid="verify-pending" role="status">
      <CallLoader label={v?.after ? "Heckling…" : "Dialling…"} />
      <p className="muted">{`Replaying the failing moment against ${versionLabel}.`}</p>
    </div>
  );
}
