import type { Metadata } from "next";
import { EmptyState } from "@/components/shell/empty-state";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Gauntlets" };

export default function GauntletsPage() {
  return (
    <>
      <PageHeader index="002" eyebrow="Test" title="Gauntlets" description="Scenario sets built for one agent." />
      <EmptyState
        icon="grid"
        title="No gauntlets yet"
        body="A gauntlet is a set of scenarios, each paired with a heckler. Create an agent first, then generate one."
        action={{ label: "Go to agents", href: "/agents" }}
      />
    </>
  );
}
