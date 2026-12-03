# Receipt

The product's signature object: one claim the agent made, the verdict, and the evidence that proves it.

## Anatomy
Eyebrow (`003 — RECEIPT`) · Severity + Verdict · the claim as a quote (`heading-m`, highlighted) · speaker and timestamp · a one-or-two-sentence reason · evidence rows (time, who, what) · audio with a marker at the claim · footer actions (Share, **Lock it**).

## Props
`index`, `outcome` (consistent, contradicted, unverified, or a call verdict), `severity`, `claim`, `speaker`, `time`, `reason`, `evidence` (`[{time, who, text}]`), `audio` (Waveform props), `actions` (nodes), `animate` (the highlight sweeps in, then the verdict pops: the reveal moment).

## Rules
- Every verdict on screen links to a receipt. No receipt, no verdict: show Inconclusive.
- Say "Consistent with the call", never "Booking confirmed": Heckle doesn't see the backend.
- Primary action is **Lock it** (turn the failure into a regression test).
