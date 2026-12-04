import type { Metadata } from "next";
import { Suspense } from "react";
import { ClaimHeckle } from "@/components/auth/claim-heckle";

export const metadata: Metadata = { title: "Claiming your heckle" };

export default function ClaimPage() {
  return (
    <Suspense>
      <ClaimHeckle />
    </Suspense>
  );
}
