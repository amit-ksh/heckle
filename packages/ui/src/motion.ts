"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { useRef, useSyncExternalStore } from "react";

gsap.registerPlugin(useGSAP);

const QUERY = "(prefers-reduced-motion: reduce)";

/** True when the user asked for reduced motion. Safe to call in effects and handlers. */
export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia && window.matchMedia(QUERY).matches;
}

function subscribe(onChange: () => void): () => void {
  if (typeof window === "undefined" || !window.matchMedia) return () => {};
  const mq = window.matchMedia(QUERY);
  mq.addEventListener?.("change", onChange);
  return () => mq.removeEventListener?.("change", onChange);
}

/** Reactive `prefers-reduced-motion` (false on the server). */
export function useReducedMotion(): boolean {
  return useSyncExternalStore(subscribe, prefersReducedMotion, () => false);
}

/**
 * Run a GSAP animation scoped to the returned ref. Reverted on unmount or when `deps` change;
 * skipped entirely under reduced motion so the final (CSS) state shows.
 */
export function useMotion<T extends Element = HTMLDivElement>(
  fn: (g: typeof gsap, el: T) => void,
  deps: unknown[] = [],
) {
  const ref = useRef<T>(null);
  useGSAP(
    () => {
      const el = ref.current;
      if (!el || prefersReducedMotion()) return;
      fn(gsap, el);
    },
    { scope: ref, dependencies: deps, revertOnUpdate: true },
  );
  return ref;
}

export { gsap };
