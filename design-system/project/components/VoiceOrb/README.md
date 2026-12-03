# VoiceOrb

The heckler's presence: a lime disc, a partial ring and 48 ticks around an ink core with a mic. Borrowed from the voice-AI language, made Heckle's with the lime and ink.

## States (GSAP)
`idle` (still), `dialing` (ring spins, ticks chase), `listening` (slow spin, small tick motion), `speaking` (ticks jump at random, disc breathes). All stop under reduced motion.

## Props
`size`, `state`, `tone="night"` for night bands, `disc={false}` for a ring-only orb (used by CallLoader).

## Use
The landing hero, the "Get heckled" page and the live call view. One orb per screen.
