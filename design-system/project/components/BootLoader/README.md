# BootLoader

The app loader: the LogoMark's channels talk back and forth while the waveform draws and clears (GSAP loop, about 2 s), over a mono label with ticking dots.

## Props
`label` (default "Warming up the hecklers"), `tone` (`night` for the dark stage), `size` (mark size, default 64), `height`.

## Use
First load of the app and full-page route loads over 400 ms. Reduced motion shows the static mark and label.
