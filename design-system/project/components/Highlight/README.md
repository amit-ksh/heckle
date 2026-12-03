# Highlight

The highlighter pen: marks the exact words a verdict rests on.

## Tones
- default (`lime-soft`): a quoted fact, such as what the caller said.
- `fail`: a contradicted claim (`fail-soft` wash with a 2px `fail` underline, readable without colour).
- `lime`: brand emphasis in marketing copy only.

## Props
`tone`, `sweep` (the highlight draws left to right, 600 ms, when it first appears), `delay` (ms).

## Rule
Highlight words that a receipt cites, never decoration in app screens.
