import type { Metadata } from "next";
import { GauntletsList } from "@/components/gauntlets/gauntlets-list";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Gauntlets" };

export default function GauntletsPage() {
  return (
    <>
      <PageHeader index="002" eyebrow="Test" title="Gauntlets" description="Scenario sets built for one agent." />
      <GauntletsList />
    </>
  );
}
