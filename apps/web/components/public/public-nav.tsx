"use client";

import Link from "next/link";
import { TopNav } from "@heckle/ui";

export function PublicNav() {
  return <TopNav links={[]} cta="Get heckled" ctaHref="/get-heckled" loginHref="/sign-in" linkComponent={Link} />;
}
