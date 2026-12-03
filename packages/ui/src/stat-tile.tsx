"use client";

import { useGSAP } from "@gsap/react";
import { useRef, useState } from "react";
import type { StatTileProps } from "./types";
import { gsap, prefersReducedMotion } from "./motion";
import { Eyebrow } from "./primitives";
import { cx } from "./utils";

export function StatTile({ label, value, unit, decimals = 0, delta, deltaTone, tone, countUp, delay = 0, index, className }: StatTileProps) {
  const isNum = typeof value === "number";
  const [shown, setShown] = useState<number | string>(value);
  const ref = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      setShown(value);
      if (typeof value !== "number" || !countUp || prefersReducedMotion()) return;
      const o = { v: 0 };
      setShown(0);
      gsap.to(o, { v: value, duration: 1.1, ease: "power3.out", delay, onUpdate: () => setShown(o.v) });
    },
    { scope: ref, dependencies: [value, countUp, delay], revertOnUpdate: true },
  );

  const txt = isNum ? Number(shown).toFixed(decimals) : shown;
  return (
    <div ref={ref} className={cx("hk-stat", tone === "lime" && "hk-stat--lime", className)}>
      <Eyebrow index={index}>{label}</Eyebrow>
      <div className="hk-stat__value">
        {txt}
        {unit ? <span className="hk-stat__unit">{unit}</span> : null}
      </div>
      {delta ? <div className={cx("hk-stat__delta", deltaTone && `hk-stat__delta--${deltaTone}`)}>{delta}</div> : null}
    </div>
  );
}
