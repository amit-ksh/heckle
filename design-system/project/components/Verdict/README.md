# Verdict

The outcome of a call, claim or fix, always as an icon plus a word. Never colour alone.

## Outcomes
- Call: `pass`, `fail`, `inconclusive` (dashed and hatched: the evidence was missing, so no verdict).
- Claim: `consistent`, `contradicted` (a false confirmation), `unverified` (only the agent's backend could prove it).
- Fix: `fix-verified` (lime: the one celebratory state), `still-failing`, `new-failure`.
- Connection: `no-answer`, `couldnt-connect`. Neutral grey: these are **never** agent failures.

## Props
`outcome`, `size` (`l` for headers and the FixCompare footer), `animate` (pops in with a small overshoot when a verdict first arrives; GSAP), `delay`.

## Rules
- Pass and fail differ by hue family (teal-blue vs red) and always by icon (check vs cross) and word.
- Show **Inconclusive** honestly; never collapse it into Pass.
