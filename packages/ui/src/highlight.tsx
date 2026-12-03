"use client";

import { useEffect, useState } from "react";
import type { HighlightProps } from "./types";
import { prefersReducedMotion } from "./motion";
import { cx } from "./utils";

/** The highlighter. With `sweep`, the wash draws across after `delay` ms (CSS transition). */
export function Highlight({ tone, sweep, delay, children }: HighlightProps) {
  const [shown, setShown] = useState(!sweep);
  useEffect(() => {
    if (!sweep) return;
    if (prefersReducedMotion()) {
      setShown(true);
      return;
    }
    const t = setTimeout(() => setShown(true), delay ?? 250);
    return () => clearTimeout(t);
  }, [sweep, delay]);
  return <mark className={cx("hk-mark-hl", tone && `hk-mark-hl--${tone}`, sweep && "is-sweep", sweep && shown && "is-in")}>{children}</mark>;
}
