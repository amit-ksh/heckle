"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { TopNav } from "@heckle/ui";

const LINKS = [
  { label: "Product", href: "#product" },
  { label: "Hecklers", href: "#hecklers" },
  { label: "Receipts", href: "#receipts" },
  { label: "Pricing", href: "/pricing" },
];
const INTRO_KEY = "heckle-logo-intro";

/** TopNav with the logo intro played once per session. */
export function SiteNav() {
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

  return <TopNav links={LINKS} ctaHref="/get-heckled" loginHref="/sign-in" animateLogo={intro} linkComponent={Link} />;
}
