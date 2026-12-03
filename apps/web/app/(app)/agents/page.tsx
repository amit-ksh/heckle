import type { Metadata } from "next";
import { AgentsView } from "@/components/pages/lists";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Agents" };

export default function AgentsPage() {
  return (
    <>
      <PageHeader index="001" eyebrow="Test" title="Agents" description="The voice agents you point Heckle at." />
      <AgentsView />
    </>
  );
}
