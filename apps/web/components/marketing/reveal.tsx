"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useReducedMotion } from "@heckle/ui";

interface RevealProps {
  children: ReactNode | ((inView: boolean) => ReactNode);
  className?: string;
  /** Fade/slide the wrapper in as well as flipping `inView`. */
  fade?: boolean;
}

/**
 * Flips `inView` to true exactly once, the first time the element scrolls into view.
 * Under reduced motion it is true immediately and no transition is applied.
 */
export function Reveal({ children, className, fade = false }: RevealProps) {
  const reduced = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);
  const [inView, setInView] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el || reduced || typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setInView(true);
          io.disconnect();
        }
      },
      { threshold: 0.15 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [reduced]);

  const pending = fade && !reduced && !inView;
  return (
    <div ref={ref} className={["lp-reveal", pending ? "is-pending" : "", className].filter(Boolean).join(" ")} data-in-view={inView}>
      {typeof children === "function" ? children(inView) : children}
    </div>
  );
}
