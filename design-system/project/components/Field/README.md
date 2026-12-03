# Field

A labelled text input with an optional hint or error.

## Props
`label`, `hint`, `error` (replaces the hint, turns the border `fail` and adds an alert icon), `mono` (for phone numbers, IDs and timestamps), plus any `<input>` attribute.

## Rules
- Labels above inputs, sentence case, no colons. Focus shows an ink border plus a `lime-soft` halo; keyboard focus also gets the `focus` ring.
- Phone numbers are always `mono` and E.164.
