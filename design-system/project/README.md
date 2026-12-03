Heckle is a QA platform that sends AI callers ("hecklers") to break a voice agent, then proves every failure with **receipts**. The brand pairs two moods: a **lab notebook** (warm paper, ink, hairline grids, numbered mono labels, a lime highlighter) and a **stage** (a black frame with a dithered texture, where the heckling happens). It's playful in the brand and serious about evidence.

## Voice and content

- Write engineer to engineer: short sentences, concrete numbers, no hype. "Contradicted at 01:42", not "AI-powered insight detected".
- Lead with the verb and use sentence case for buttons and titles: "Get heckled", "Lock it", "Rerun gauntlet". Use "you" for the user; Heckle speaks as "we" only in marketing.
- Personas have character; verdicts don't. Jokes live only in a heckler's attitude line ("Actually, make that four.").
- Be honest by default: show **Inconclusive** and **Unverified** whenever they apply. Say "Consistent with the call", never "Booking confirmed": Heckle can't see the agent's backend.
- Keep the product vocabulary exact: heckler, gauntlet, run, receipt, Claim Check, Lock it, Fix verified, report card.
- Times are `mm:ss` in mono (`01:42`). Phone numbers are E.164 in mono (`+1 415 555 0142`). Number sequences with zero-padded three digits (`001`).
- No emoji, no exclamation marks in the product UI.

## Themes

- **Paper** (`light`, the default) for the app and most of the landing page. **Stage** (`dark`) is the same system on black; every token has a value in both.
- The `night` family (`night`, `night-raised`, `night-line`, `night-ink`) stays dark in **both** themes. Use it for the landing hero, CTA bands and loaders that sit on the stage.

## Colour

- Page background is `paper`; cards, panels, inputs and table rows are `paper-raised`; wells, hover rows and transcript backgrounds are `paper-sunken`.
- Text: `ink` for primary text, `ink-muted` for descriptions and meta, `ink-faint` for eyebrow numbers, timestamps and placeholders. All three pass 4.5:1 on every paper surface in both themes.
- Dividers: `line` for decorative hairlines, `line-strong` for any border that defines a control (inputs, secondary buttons, tabs, frames; 3:1 or better).
- **Lime is the highlighter, not a text colour.** Use `lime` for the one primary action per view, the active tab, the North Star stat (Fixes verified), the `fix-verified` verdict and the heckler's speaker marker. Text on lime is `on-lime`. On paper, a lime fill always carries an `on-lime` border, because lime and paper have almost the same luminance.
- `lime-soft` is the highlighter wash behind quoted facts and the selected table row.
- Outcomes: `pass` / `pass-soft` (teal-blue, deliberately off the red–green axis), `fail` / `fail-soft` (contradicted, fail), `warn` / `warn-soft` (unverified, medium, new failure). Every outcome is also an icon and a word: never colour alone.
- Connection outcomes (no answer, couldn't connect) are neutral grey. They are never agent failures.
- Focus: a 2px solid `focus` ring with a 2px offset on every interactive element (ink on paper, lime on stage).

## Type

- Three families, all on Google Fonts (loaded by `components/bundle.css`):
  - **Instrument Sans** (`--font-sans`): UI and headlines.
  - **Instrument Serif** italic (`--font-serif`): one accent word per headline.
  - **Geist Mono** (`--font-mono`): timestamps, numbers, eyebrows, evidence.
- Headlines: `display-xl` (hero), `display-l` (landing sections), `display-m`; tight leading (0.92–1.04) and negative tracking. In a headline, set exactly **one** word in the serif italic (`accent-serif`, or `<span class="hk-serif">`): "Get heckled *before* your customers do." Never a whole sentence.
- App titles: `heading-l` (page), `heading-m` (card titles, a receipt's claim), `heading-s` (panel titles, heckler names).
- Reading: `body-l` (landing), `body` (default, 15/24), `body-s` (tables, captions), `button`.
- Mono: `eyebrow` (11px, uppercase, +0.08em) above every section and card; `mono-s` for timestamps and IDs; `mono-m` for metrics in running text; `numeral-l` for stat values. Use tabular numerals everywhere numbers line up.

## Space, layout, radius

- 4px base: `space-1` 4 … `space-10` 128. Card padding is `space-5`, frame padding `space-6`–`space-7`. Landing sections are separated by `space-9`, dashboard panels by `space-5`.
- **Controls are nearly square** (`radius-xs` 2px): buttons, tabs, inputs. **Containers are rounded**: cards and receipts `radius-m` 12px, the night stage `radius-l` 20px. Badges and verdicts use `radius-s`; dots and the orb use `radius-pill`.
- Use borders, not shadows. `shadow-pop` is only for menus, popovers and a sticky player.
- Grids are drawn with hairlines (`line`): numbered cells sit side by side with a 1px divider, like a lab notebook.

## Signature motifs

- **Numbered eyebrows** (`Eyebrow`): `001 — RECEIPT`. Every section and card gets one.
- **Registration ticks** (`Frame`): small crosshair ticks on the four corners of the hero frame and evidence frames. Use at most two framed elements per screen.
- **Stipple** (`Frame stipple`): a dithered dot field (`night-ink` at a 6px pitch) masked to a soft blob on the night stage. It's Heckle's only "imagery": no photos, no illustrations, no 3D.
- **Highlighter** (`Highlight`): the exact words a verdict rests on. `fail` tone for a contradicted claim (wash plus underline), default `lime-soft` for quoted caller facts.
- **Voice orb** (`VoiceOrb`): the heckler's presence: lime disc, ring and ticks around an ink core with a mic.
- **Ghost wordmark**: the landing footer sets `heckle` at around 300px in `paper-sunken`, a quiet sign-off.

## Motion

- **GSAP** (shipped in `components/lib/gsap.min.js`, global `gsap`) runs orchestrated motion: the logo intro and loop, loaders, the verdict pop, stat count-ups and the orb. In the app, use `gsap` with `@gsap/react`'s `useGSAP` for the same effects.
- **CSS** runs micro-interactions: button lift and press, link underline, tab indicator slide, row hover, live-status ping, the highlighter sweep.
- Durations: 120 ms (press, hover), 160–280 ms (state changes, tab indicator), 450–600 ms (reveals: verdict pop, highlight sweep), about 1.1 s (count-up), 1.6–2.2 s (loader loops).
- Easing: enters `power2.out` / `cubic-bezier(.2,.8,.2,1)`; loops `power2.inOut` / `sine.inOut`; the verdict pop `back.out(2.2)`, the only overshoot in the system.
- **The reveal moment**: on a receipt, the highlight sweeps across the claim, then the verdict pops. Use it once per receipt, on first view only.
- Under `prefers-reduced-motion: reduce`, every GSAP effect is skipped (`useGsap` checks) and CSS animations collapse to 1 ms. The final state always shows.
- No confetti, no parallax, no bouncing layouts. Lime on `fix-verified` is the celebration.

## Loading states

- **App or route load**: `BootLoader`, the logo's two channels talking back and forth while the wave draws (night or paper).
- **Dialing**: `CallLoader`, a ring-only orb spinning, with the number in mono.
- **Judging**: `JudgingLoader`, receipt lines highlighted one by one, then a Contradicted stamp.
- **Inline** (buttons, cells): `Meter`, four bouncing level bars.
- **Content**: `Skeleton` blocks shaped like what's coming, pulsing by opacity only. Show any loader for at least 300 ms to avoid flashing.

## Landing page recipe

1. `TopNav` (logo intro once, five links, ghost "Log in", primary "Get heckled").
2. Hero: a night `Frame` with `stipple`. Left: eyebrow `001 — VOICE AGENT QA`, a display headline with one serif word, a `body-l` sub-line, primary plus inverse buttons. Right: `VoiceOrb` speaking. Bottom: a strip of small night modules (version, "Works with …" in mono text, live status, "Owned numbers only").
3. `002 — How it works`: a `display-l` headline and five flat `NumberedCard`s in a hairline grid (Point, Heckle, Receipt, Lock, Verify).
4. `003 — Claim Check`: copy plus `Tabs` and a claim list on the left, an animated `Receipt` on the right.
5. `004 — Hecklers`: three `HecklerCard`s.
6. `005 — Fix verified`: copy plus an animated `FixCompare`.
7. A night CTA frame with a phone `Field` and "Call me", then the ghost-wordmark footer.

See the **LandingPage** card for the full composition.

## Dashboard recipe

- Shell: `SideNav` (232px) and a main column on `paper`.
- Header: mono breadcrumb, `heading-l` title with a version `Badge`, `LiveStatus`, and actions (secondary "Share report card", primary "Rerun gauntlet").
- Four `StatTile`s at most; exactly one `tone="lime"` (Fixes verified, the North Star).
- Body: `RunTable` with transcript (`Waveform` plus `TranscriptTurn`s) on the left, `Receipt`s on the right. Selecting a row loads its call; markers on the waveform link to receipts and turns.

See the **DashboardPage** card.

## Logo

- Use the `Logo` component (mark plus live wordmark `heckle`, Instrument Sans 600, -0.035em). The mark is an **H made of two channels, heckler and agent, joined by a waveform**: the heckle.
- On paper use the ink tile (default). On night or in the dark theme use the lime tile (`tone="night"`).
- Clear space is half the mark's height. Minimum size is 16px. Don't recolour, outline, rotate or redraw it.
- Static SVGs for favicons and social cards are in the **Logos** asset group.

## Iconography

- One stroke set, built into the bundle (`Icon`): 24px grid, 1.75 stroke, round caps and joins, `currentColor`. Sizes: 14 in badges, 16 in buttons and nav, 20–28 in cards.
- No emoji and no second icon family. Partner names (Twilio, Vapi, Retell, LiveKit, Pipecat) appear as mono text, not logos.

## Accessibility

- Text meets 4.5:1 and control borders, rings and icons meet 3:1 in both themes (values in each token's note).
- Status is never colour alone: every Verdict, Severity and LiveStatus has an icon or shape plus a word.
- All interactive elements are reachable by keyboard and show the `focus` ring. Table rows are focusable and open the call.
- Respect reduced motion (see Motion).
