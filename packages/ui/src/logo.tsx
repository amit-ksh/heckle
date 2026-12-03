"use client";

import type { LogoMarkProps, LogoProps } from "./types";
import { useMotion } from "./motion";
import { cx } from "./utils";

/* The mark: an "H" made of two channels (heckler and agent) joined by a waveform: the heckle. */
const WAVE_D = "M12 16 L13.6 16 L15 11.6 L17 20.4 L18.4 16 L20 16";

export function LogoMark({ size = 32, tone, animate, fixed, label, className }: LogoMarkProps) {
  const ref = useMotion<SVGSVGElement>(
    (g, el) => {
      const bars = el.querySelectorAll(".hk-mark__bar");
      const wave = el.querySelector<SVGPathElement>(".hk-mark__wave");
      if (!wave || !animate) return;
      const len = wave.getTotalLength ? wave.getTotalLength() : 20;
      g.set(wave, { strokeDasharray: len, strokeDashoffset: len });
      g.set(bars, { transformOrigin: "50% 100%" });
      if (animate === "loop") {
        g.timeline({ repeat: -1, repeatDelay: 0.15, defaults: { ease: "power2.inOut" } })
          .fromTo(bars[0], { scaleY: 0.35 }, { scaleY: 1, duration: 0.32 })
          .to(wave, { strokeDashoffset: 0, duration: 0.36, ease: "power2.out" }, "-=0.08")
          .fromTo(bars[1], { scaleY: 0.35 }, { scaleY: 1, duration: 0.32 }, "-=0.14")
          .to(bars[0], { scaleY: 0.55, duration: 0.24 }, "+=0.12")
          .to(bars[0], { scaleY: 1, duration: 0.24 })
          .to(wave, { strokeDashoffset: -len, duration: 0.36, ease: "power2.in" }, "+=0.2")
          .to(bars, { scaleY: 0.35, duration: 0.28, stagger: 0.08 }, "-=0.2");
      } else {
        g.timeline({ defaults: { ease: "power3.out" } })
          .from(el.querySelector(".hk-mark__tile"), { scale: 0.6, opacity: 0, transformOrigin: "50% 50%", duration: 0.4 })
          .fromTo(bars, { scaleY: 0 }, { scaleY: 1, duration: 0.45, stagger: 0.1, ease: "back.out(2)" }, "-=0.15")
          .to(wave, { strokeDashoffset: 0, duration: 0.5 }, "-=0.2");
      }
    },
    [animate],
  );
  const decorative = label === "";
  return (
    <svg
      ref={ref}
      className={cx("hk-mark", tone === "night" && "hk-mark--night", fixed && "hk-mark--fixed", className)}
      width={size}
      height={size}
      viewBox="0 0 32 32"
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : (label ?? "Heckle")}
      aria-hidden={decorative ? true : undefined}
    >
      <rect className="hk-mark__tile" x={0} y={0} width={32} height={32} rx={8} />
      <rect className="hk-mark__bar" x={7} y={7} width={5} height={18} rx={2.5} />
      <rect className="hk-mark__bar" x={20} y={7} width={5} height={18} rx={2.5} />
      <path className="hk-mark__wave" d={WAVE_D} strokeWidth={2.4} />
    </svg>
  );
}

/** The lockup: mark plus live wordmark "heckle". */
export function Logo({ size = 28, tone, animate, markOnly, href, className }: LogoProps) {
  const inner = (
    <>
      <LogoMark size={size} tone={tone} animate={animate} label="" />
      {markOnly ? null : (
        <span className="hk-logo__word" style={{ fontSize: `${Math.round(size * 0.82)}px` }}>
          heckle
        </span>
      )}
    </>
  );
  const cls = cx("hk-logo", tone === "night" && "hk-logo--night", className);
  return href ? (
    <a className={cls} href={href} aria-label="Heckle">
      {inner}
    </a>
  ) : (
    <span className={cls} role="img" aria-label="Heckle">
      {inner}
    </span>
  );
}
