"use client";

import type { BootLoaderProps, CallLoaderProps, JudgingLoaderProps } from "./types";
import { LogoMark } from "./logo";
import { useMotion } from "./motion";
import { Eyebrow } from "./primitives";
import { Verdict } from "./verdict";
import { VoiceOrb } from "./voice-orb";
import { cx } from "./utils";

export function BootLoader({ label, tone, size = 64, height, className }: BootLoaderProps) {
  return (
    <div
      className={cx("hk-boot", tone === "night" && "hk-boot--night", className)}
      role="status"
      aria-live="polite"
      style={height ? { minHeight: `${height}px` } : undefined}
    >
      <LogoMark size={size} animate="loop" tone={tone} fixed={tone === "night"} label="" />
      <span className="hk-loader__label">
        {label || "Warming up the hecklers"}
        <span className="hk-dots" />
      </span>
    </div>
  );
}

export function CallLoader({ number = "+1 415 555 0142", label = "Dialing", tone, size = 120, className }: CallLoaderProps) {
  return (
    <div className={cx("hk-loader", tone === "night" && "hk-loader--night", className)} role="status" aria-live="polite">
      <VoiceOrb size={size} state="dialing" tone={tone} disc={false} label="" />
      <span className="hk-loader__label">
        {label}{" "}
        <span className="hk-mono" style={{ color: "inherit" }}>
          {number}
        </span>
      </span>
    </div>
  );
}

const WIDTHS = ["92%", "78%", "64%", "86%"];

export function JudgingLoader({ label, index = "003", className }: JudgingLoaderProps) {
  const ref = useMotion<HTMLDivElement>((g, el) => {
    const lines = el.querySelectorAll(".hk-scan__line > b");
    const stamp = el.querySelector(".hk-scan__stamp");
    g.timeline({ repeat: -1, repeatDelay: 0.6 })
      .set(lines, { scaleX: 0 })
      .set(stamp, { scale: 0.6, opacity: 0 })
      .to(lines, { scaleX: 1, duration: 0.45, ease: "power2.inOut", stagger: 0.32 })
      .to(stamp, { scale: 1, opacity: 1, duration: 0.4, ease: "back.out(2.4)" }, "-=0.1")
      .to([lines, stamp], { opacity: 0, duration: 0.3 }, "+=0.9")
      .set(lines, { opacity: 1 });
  }, []);
  return (
    <div className={cx("hk-loader", className)} role="status" aria-live="polite">
      <div ref={ref} className="hk-scan">
        <Eyebrow index={index}>Claim Check</Eyebrow>
        {WIDTHS.map((w, i) => (
          <div key={i} className={cx("hk-scan__line", i === 2 && "is-claim")} style={{ width: w }}>
            <b />
          </div>
        ))}
        <div className="hk-scan__stamp">
          <Verdict outcome="contradicted" />
        </div>
      </div>
      <span className="hk-loader__label">
        {label || "Checking every claim"}
        <span className="hk-dots" />
      </span>
    </div>
  );
}
