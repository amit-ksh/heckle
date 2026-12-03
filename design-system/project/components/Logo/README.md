# Logo

The Heckle lockup: the mark plus the lowercase wordmark `heckle`, set in Instrument Sans 600 at -0.035em.

**The mark** is an "H" made of two channels, the heckler and the agent, joined by a waveform: the heckle that interrupts them. It mirrors the product's dual-channel recording.

## Use
- `size` is the mark's height in px; the wordmark scales with it (0.82 × size). Use 24–28 in navigation, 40+ on splash screens.
- `tone="night"` on night bands and in the dark theme: lime tile, ink channels and wave.
- `animate="intro"` plays once on first paint (landing nav, splash). Never on every route change.
- `markOnly` for favicons, avatars and tight spaces. `href` renders it as a link.

## Don't
- Don't recolour the wave, stretch the mark or set the wordmark in another face.
- Don't put the paper-tile mark on lime: use `tone="night"` there.
- Keep clear space of half the mark's height on every side.

Static files for other tools are in the **Logos** asset group.
