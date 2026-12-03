"use client";

import type { IconName, Outcome, VerdictProps } from "./types";
import { Icon } from "./icon";
import { useMotion } from "./motion";
import { cx } from "./utils";

export const VERDICTS: Record<Outcome, { label: string; tone: string; icon: IconName }> = {
  pass: { label: "Pass", tone: "pass", icon: "check" },
  fail: { label: "Fail", tone: "fail", icon: "cross" },
  inconclusive: { label: "Inconclusive", tone: "hatch", icon: "question" },
  consistent: { label: "Consistent", tone: "pass", icon: "check" },
  contradicted: { label: "Contradicted", tone: "fail", icon: "cross" },
  unverified: { label: "Unverified", tone: "warn", icon: "question" },
  "fix-verified": { label: "Fix verified", tone: "lime", icon: "check" },
  "still-failing": { label: "Still failing", tone: "fail", icon: "cross" },
  "new-failure": { label: "New failure", tone: "warn", icon: "alert" },
  "no-answer": { label: "No answer", tone: "neutral", icon: "phone" },
  "couldnt-connect": { label: "Couldn't connect", tone: "neutral", icon: "phone" },
};

/** Always an icon plus a word: status is never colour alone. */
export function Verdict({ outcome, size, animate, delay = 0, children, className }: VerdictProps) {
  const v = VERDICTS[outcome] ?? VERDICTS.inconclusive;
  const ref = useMotion<HTMLSpanElement>(
    (g, el) => {
      if (!animate) return;
      g.from(el, { scale: 0.7, opacity: 0, duration: 0.45, ease: "back.out(2.2)", delay });
    },
    [animate, outcome],
  );
  return (
    <span ref={ref} className={cx("hk-verdict", `hk-verdict--${v.tone}`, size === "l" && "hk-verdict--l", className)}>
      <Icon name={v.icon} size={size === "l" ? 16 : 14} strokeWidth={2.25} />
      {children || v.label}
    </span>
  );
}
