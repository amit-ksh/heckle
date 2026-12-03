"use client";

import type { VoiceOrbProps } from "./types";
import { Icon } from "./icon";
import { useMotion } from "./motion";
import { cx } from "./utils";

const LABELS = { idle: "Heckler idle", dialing: "Dialing", listening: "Heckler listening", speaking: "Heckler speaking" } as const;

export function VoiceOrb({ size = 160, state = "idle", tone, disc, label, className }: VoiceOrbProps) {
  const count = 48;
  const ref = useMotion<HTMLDivElement>(
    (g, el) => {
      const ring = el.querySelector(".hk-orb__ring");
      const ticks = el.querySelectorAll(".hk-orb__ticks i");
      if (state === "dialing") {
        g.to(ring, { rotation: 360, duration: 1.6, ease: "none", repeat: -1 });
        g.fromTo(ticks, { opacity: 0.15 }, { opacity: 1, duration: 0.5, stagger: { each: 0.03, repeat: -1, yoyo: true } });
      } else if (state === "speaking" || state === "listening") {
        g.to(ring, { rotation: 360, duration: state === "speaking" ? 6 : 12, ease: "none", repeat: -1 });
        g.to(ticks, {
          scaleY: () => 0.6 + Math.random() * (state === "speaking" ? 2.6 : 1.2),
          duration: 0.18,
          ease: "sine.inOut",
          repeat: -1,
          yoyo: true,
          repeatRefresh: true,
          stagger: { each: 0.012, from: "random" },
        });
        const discEl = el.querySelector(".hk-orb__disc");
        if (discEl) g.to(discEl, { scale: state === "speaking" ? 1.04 : 1.015, duration: 0.6, yoyo: true, repeat: -1, ease: "sine.inOut" });
      }
    },
    [state],
  );
  const r = size / 2 - 4;
  const ticks = Array.from({ length: count }, (_, i) => {
    const len = 4 + ((i * 37) % 7);
    return <i key={i} style={{ height: `${len}px`, transform: `rotate(${(i * 360) / count}deg) translateY(${-r}px)` }} />;
  });
  return (
    <div
      ref={ref}
      className={cx("hk-orb", `hk-orb--${state}`, tone === "night" && "hk-orb--night", className)}
      style={{ width: `${size}px`, height: `${size}px` }}
      role="img"
      aria-label={label || LABELS[state] || state}
    >
      {disc === false ? null : <div className="hk-orb__disc" />}
      <div className="hk-orb__ring" />
      <div className="hk-orb__ticks">{ticks}</div>
      <div className="hk-orb__core">
        <Icon name="mic" size={Math.max(14, Math.round(size / 7))} />
      </div>
    </div>
  );
}
