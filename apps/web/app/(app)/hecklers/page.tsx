import type { Metadata } from "next";
import { HecklersView } from "@/components/pages/lists";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Hecklers" };

export default function HecklersPage() {
  return (
    <>
      <PageHeader index="003" eyebrow="Test" title="Hecklers" description="The callers that try to break your agent." />
      <HecklersView />
    </>
  );
}
