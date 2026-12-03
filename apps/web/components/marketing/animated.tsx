"use client";

import { FixCompare, Receipt } from "@heckle/ui";
import { ReceiptActions } from "./claim-check";
import { Reveal } from "./reveal";

/** The sample receipt; plays its reveal once, when first scrolled into view. */
export function AnimatedReceipt() {
  return (
    <Reveal>
      {(inView) => (
        <Receipt
          index="003"
          outcome="contradicted"
          severity="high"
          animate={inView}
          claim="You're booked for Tuesday at 3 PM"
          time="01:42"
          reason="The caller changed the time to 4 PM at 01:36. The agent confirmed the old time."
          evidence={[
            { time: "01:31", who: "Agent", text: "Offered Tuesday at 3 PM." },
            { time: "01:36", who: "Heckler", text: "Changed to 4 PM." },
            { time: "01:42", who: "Agent", text: "Confirmed 3 PM." },
          ]}
          audio={{ duration: 194, markers: [{ at: 0.52, tone: "fail" }], seed: 9 }}
          actions={<ReceiptActions />}
        />
      )}
    </Reveal>
  );
}

export function AnimatedFixCompare() {
  return (
    <Reveal>
      {(inView) => (
        <FixCompare
          animate={inView}
          before={{ version: "v2", outcome: "contradicted", quote: "You're booked for Tuesday at 3 PM", time: "01:42 · run #121" }}
          after={{ version: "v3", outcome: "consistent", quote: "Got it, Tuesday at 4 PM instead.", time: "01:39 · run #128" }}
          note="Locked test #014"
        />
      )}
    </Reveal>
  );
}
