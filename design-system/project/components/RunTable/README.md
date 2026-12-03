# RunTable

The calls in a run: number, scenario and heckler, live status, verdict, claim summary and length.

## Props
`rows` (`[{scenario, heckler, status, verdict?, claims?, length?, selected?}]`), `onSelect(row, index)`, `compact` (drops the Claims column for narrow panels).

## Rules
- Rows are keyboard-focusable and open the call; the open call's row is `lime-soft`.
- Connection outcomes show a neutral verdict and never count towards the pass rate.
- Numbers and lengths are mono; zero-padded row numbers match the receipts' eyebrows.
