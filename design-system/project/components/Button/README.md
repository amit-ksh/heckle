# Button

Square-cornered actions (`radius-xs`), verb first, sentence case: "Get heckled", "Lock it", "Rerun".

## Variants
- **primary**: lime fill, ink text and border. At most one per view: the thing the page is for (start a run, get heckled). Hover lifts it 2px onto a hard ink shadow; press drops it back.
- **secondary** (default): paper-raised with a `line-strong` border.
- **ghost**: toolbar and table actions.
- **inverse**: on night bands only.
- **danger**: destructive or irreversible ("Lock it" is permanent).

## Props
`variant`, `size` (`s` 32px, `m` 40px, `l` 48px), `icon` / `iconRight` (Icon names), `arrow` (a trailing arrow that nudges right on hover), `loading` (swaps the label for the Meter and sets `aria-busy`), plus any `<button>` attribute.

## Don't
- No two primaries side by side; no icons without labels except in a toolbar with `aria-label`.
