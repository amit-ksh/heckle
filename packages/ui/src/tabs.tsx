"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { TabsProps } from "./types";
import { Icon } from "./icon";
import { cx } from "./utils";

/** Sliding lime indicator. Controlled via `value`, otherwise uncontrolled from `defaultValue`. */
export function Tabs({ items = [], value, defaultValue, onChange, label, className }: TabsProps) {
  const [inner, setInner] = useState<string | undefined>(defaultValue ?? items[0]?.id);
  const val = value !== undefined ? value : inner;
  const wrap = useRef<HTMLDivElement>(null);
  const ind = useRef<HTMLSpanElement>(null);
  const [fade, setFade] = useState({ start: false, end: false });

  useLayoutEffect(() => {
    const place = () => {
      const w = wrap.current;
      const i = ind.current;
      const btn = w?.querySelector<HTMLElement>(".hk-tab.is-active");
      if (!i || !btn) return;
      i.style.width = `${btn.offsetWidth}px`;
      i.style.transform = `translateX(${btn.offsetLeft - 3}px)`;
    };
    place();
    window.addEventListener("resize", place);
    document.fonts?.ready?.then(place);
    return () => window.removeEventListener("resize", place);
  });

  // Fade edges appear only on the sides that still have hidden tabs; the active tab is kept in view.
  useEffect(() => {
    const w = wrap.current;
    if (!w) return;
    const update = () => {
      const start = w.scrollLeft > 1;
      const end = w.scrollLeft + w.clientWidth < w.scrollWidth - 1;
      setFade((f) => (f.start === start && f.end === end ? f : { start, end }));
    };
    update();
    w.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    const active = w.querySelector<HTMLElement>(".hk-tab.is-active");
    if (active && w.scrollWidth > w.clientWidth) {
      const left = active.offsetLeft - 24;
      const right = active.offsetLeft + active.offsetWidth + 24 - w.clientWidth;
      if (left < w.scrollLeft) w.scrollLeft = Math.max(0, left);
      else if (right > w.scrollLeft) w.scrollLeft = right;
    }
    return () => {
      w.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, [val, items.length]);

  function onKeyDown(e: React.KeyboardEvent<HTMLDivElement>) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const idx = items.findIndex((it) => it.id === val);
    const next = items[(idx + (e.key === "ArrowRight" ? 1 : items.length - 1)) % items.length];
    if (!next) return;
    e.preventDefault();
    setInner(next.id);
    onChange?.(next.id);
    wrap.current?.querySelectorAll<HTMLElement>(".hk-tab")[items.indexOf(next)]?.focus();
  }

  return (
    // Roving tabindex lives on the tabs; the tablist itself only handles arrow keys.
    // eslint-disable-next-line jsx-a11y/interactive-supports-focus
    <div ref={wrap} className={cx("hk-tabs", fade.start && "hk-tabs--fade-start", fade.end && "hk-tabs--fade-end", className)} role="tablist" aria-label={label} onKeyDown={onKeyDown}>
      <span ref={ind} className="hk-tabs__ind" aria-hidden="true" />
      {items.map((it) => {
        const on = it.id === val;
        return (
          <button
            key={it.id}
            type="button"
            role="tab"
            aria-selected={on}
            tabIndex={on ? 0 : -1}
            className={cx("hk-tab", on && "is-active")}
            onClick={() => {
              setInner(it.id);
              onChange?.(it.id);
            }}
          >
            {it.icon ? <Icon name={it.icon} /> : null}
            <span>{it.label}</span>
            {it.count != null ? <span className="hk-tab__count">{it.count}</span> : null}
          </button>
        );
      })}
    </div>
  );
}
