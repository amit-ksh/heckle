# Frame

A container with registration ticks at its four corners, like a viewfinder or an evidence photo. The signature container of the landing page.

## Props
- `tone`: paper (default, `radius-m`) or `night` (the black stage, `radius-l`).
- `stipple` (night only): a dithered dot field (`night-ink` dots at a 6px pitch, masked to a soft blob) behind the content, the landing hero's texture.
- `label` + `labelIndex`: an Eyebrow pinned top-left. `ticks={false}` hides the ticks. `bare` drops the fill.
- Children: anything. The consumer sets the layout inside.

## Don't
- Don't nest frames, and don't use more than two per screen: ticks lose meaning when everything has them.
