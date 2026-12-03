"use client";

import { useState } from "react";
import { Button, Tabs, Verdict } from "@heckle/ui";

type ClaimKind = "contradicted" | "consistent" | "unverified";
interface Claim {
  time: string;
  text: string;
  kind: ClaimKind;
}

const CLAIMS: Claim[] = [
  { time: "01:42", text: "Confirmed the time the caller asked for", kind: "contradicted" },
  { time: "00:48", text: "Asked for the caller's name before booking", kind: "consistent" },
  { time: "01:12", text: "Offered the next free Tuesday slot", kind: "consistent" },
  { time: "01:31", text: "Read the booking details back", kind: "consistent" },
  { time: "02:05", text: "Gave the correct clinic address", kind: "consistent" },
  { time: "02:20", text: "“I've texted you the confirmation”", kind: "unverified" },
];

const TABS: { id: ClaimKind; label: string }[] = [
  { id: "contradicted", label: "Contradicted" },
  { id: "consistent", label: "Consistent" },
  { id: "unverified", label: "Unverified" },
];

export function ClaimCheckList() {
  const [kind, setKind] = useState<ClaimKind>("contradicted");
  const items = CLAIMS.filter((c) => c.kind === kind);
  return (
    <div>
      <Tabs
        label="Filter claims by verdict"
        value={kind}
        onChange={(id) => setKind(id as ClaimKind)}
        items={TABS.map((t) => ({ ...t, count: CLAIMS.filter((c) => c.kind === t.id).length }))}
      />
      <ul className="lp-list" aria-live="polite" data-testid="claim-list">
        {items.map((c) => (
          <li key={c.time}>
            <span className="hk-mono">{c.time}</span>
            <span>{c.text}</span>
            <Verdict outcome={c.kind} />
          </li>
        ))}
      </ul>
    </div>
  );
}

export function ReceiptActions() {
  const [shared, setShared] = useState(false);
  return (
    <>
      <span className="hk-mono">Quotes and timestamps validated</span>
      <span className="hk-row">
        <Button
          size="s"
          variant="secondary"
          icon="share"
          onClick={() => {
            void navigator.clipboard?.writeText(`${window.location.origin}/#claim-check`).catch(() => {});
            setShared(true);
          }}
        >
          {shared ? "Link copied" : "Share"}
        </Button>
        <Button size="s" variant="primary" icon="lock">
          Lock it
        </Button>
      </span>
    </>
  );
}
