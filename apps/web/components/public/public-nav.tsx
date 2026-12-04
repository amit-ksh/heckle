"use client";

import Link from "next/link";
import { TopNav } from "@heckle/ui";

export function PublicNav() {
  return <TopNav links={[{ label: "Pricing", href: "/pricing" }]} cta="Get heckled" ctaHref="/get-heckled" loginHref="/sign-in" linkComponent={Link} />;
}
