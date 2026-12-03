"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, TopNav } from "@heckle/ui";

const LINKS = ["Product", "Hecklers", "Receipts"];
const INTRO_KEY = "heckle-logo-intro";

/** TopNav + logo intro once per session + a menu button below 768px. */
export function SiteNav() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [intro, setIntro] = useState(false);

  useEffect(() => {
    try {
      if (!sessionStorage.getItem(INTRO_KEY)) {
        sessionStorage.setItem(INTRO_KEY, "1");
        setIntro(true);
      }
    } catch {
      /* storage unavailable: skip the intro */
    }
  }, []);

  return (
    // The wrapper only delegates the TopNav CTA click; the real controls inside are buttons.
    // eslint-disable-next-line jsx-a11y/no-static-element-interactions, jsx-a11y/click-events-have-key-events
    <div
      className="lp-nav"
      onClick={(e) => {
        // TopNav's CTA is a plain button; route it from here.
        if ((e.target as Element).closest(".hk-topnav__actions .hk-btn--primary")) router.push("/get-heckled");
      }}
    >
      <TopNav links={LINKS} animateLogo={intro} />
      <Button
        className="lp-nav__menu"
        variant="secondary"
        size="s"
        icon="list"
        aria-expanded={open}
        aria-controls="lp-menu"
        onClick={() => setOpen((v) => !v)}
      >
        Menu
      </Button>
      {open ? (
        <nav id="lp-menu" className="lp-menu" aria-label="Menu">
          {LINKS.map((l) => (
            <a key={l} className="hk-link" href={`#${l.toLowerCase()}`} onClick={() => setOpen(false)}>
              {l}
            </a>
          ))}
          <a className="hk-link" href="/get-heckled">
            Get heckled
          </a>
        </nav>
      ) : null}
    </div>
  );
}
