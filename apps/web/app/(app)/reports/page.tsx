import type { Metadata } from "next";
import { EmptyState } from "@/components/shell/empty-state";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Report cards" };

export default function ReportcardsPage() {
  return (
    <>
      <PageHeader index="007" eyebrow="Results" title="Report cards" description="Shareable summaries of a run." />
      <EmptyState
        icon="report"
        title="No report cards yet"
        body="Finish a run, then share a report card with receipts for every claim."
        action={{ label: "See runs", href: "/runs" }}
      />
    </>
  );
}
