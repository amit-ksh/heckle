# FixCompare

Before and after for a locked test, ending in **Fix verified**, **Still failing** or **New failure**.

## Props
`before` and `after` (`{version, outcome, quote, time}`), `result` (`fix-verified` | `still-failing` | `new-failure`), `note`, `animate` (the after verdict and result pop in after the panel appears).

## Rules
- The after side reruns the same scenario and heckler, not the same words: say so in `note`.
- `fix-verified` is the only place lime marks a result. Make it feel earned: one reveal, no confetti.
