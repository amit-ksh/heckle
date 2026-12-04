import type { Metadata } from "next";
import { HecklersLibrary, NewHecklerButton } from "@/components/gauntlets/hecklers-library";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Hecklers" };

export default function HecklersPage() {
  return (
    <>
      <PageHeader index="003" eyebrow="Test" title="Hecklers" description="The callers that try to break your agent." actions={<NewHecklerButton />} />
      <HecklersLibrary />
    </>
  );
}
