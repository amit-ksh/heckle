import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/shell/page-header";
import { NewRun } from "@/components/runs/new-run";
import "@/components/runs/runs.css";

export const metadata: Metadata = { title: "New run" };

export default function NewRunPage() {
  return (
    <>
      <PageHeader eyebrow="Runs" title="New run" description="Check the estimate, then start. Nothing is dialled until you confirm." />
      <Suspense fallback={null}>
        <NewRun />
      </Suspense>
    </>
  );
}
