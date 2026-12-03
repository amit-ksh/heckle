# LogoMark

The mark on its own: an ink tile, two paper channels and a lime waveform crossbar (viewBox 32 × 32, tile radius 8).

## Use
- `size` in px (16 is the smallest legible size; favicons use the static asset).
- `animate`: `"intro"` (tile scales in, channels rise, wave draws: about 1 s, once), `"loop"` (channels talk back and forth while the wave draws and clears: the app's loading signature, used by `BootLoader`). Both need GSAP on the page and are skipped under reduced motion.
- `tone="night"` gives the lime tile with ink channels; add `fixed` to keep a colour scheme regardless of the page's theme.

## Don't
- Don't loop it next to content that is ready: the loop means "wait".
