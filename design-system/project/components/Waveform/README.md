# Waveform

Call audio as bars, with markers for receipts and an optional player.

## Props
`bars` (count, default 64), `values` (0–1 per bar; otherwise a stable pattern from `seed`), `height`, `progress` (0–1), `markers` (`[{at: 0–1, tone: 'fail' | 'lime', label}]`: fail = a contradicted claim, lime/ink = a truth change or note), `controls` (lime play button, mm:ss elapsed and total), `duration` (seconds), `dual` (alternating lime segments mark the heckler's channel), `playing`, `speed`.

## Rules
- Markers always match a receipt or transcript turn; clicking one should seek there and open it.
- Played bars turn ink; the playhead is a 2px ink line.
