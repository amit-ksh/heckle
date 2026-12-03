# LiveStatus

Where a call is in its lifecycle: a dot plus a mono label.

## States
`queued` → `dialing` (pinging ring) → `in-call` (pinging ring, ink) → `judging` (amber blink) → `done` (pass colour). Connection outcomes `no-answer`, `couldnt-connect`, `timed-out` and `cancelled` use a dashed hollow dot, because they are not agent failures.

## Use
Run tables, the live run header, call drawers. Pair with a Verdict once judging finishes; LiveStatus says *where*, Verdict says *how it went*.
