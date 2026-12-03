import type { Metadata } from "next";
import { PageHeader } from "@/components/shell/page-header";
import { RunsList } from "@/components/runs/runs-list";
import "@/components/runs/runs.css";

export const metadata: Metadata = { title: "Runs" };

export default function RunsPage() {
  return (
    <>
      <PageHeader index="004" eyebrow="Results" title="Runs" description="Every gauntlet run, with its pass rate and contradicted claims." />
      <RunsList />
    </>
  );
}
