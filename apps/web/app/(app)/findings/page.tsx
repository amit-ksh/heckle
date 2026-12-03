import type { Metadata } from "next";
import { FindingsList } from "@/components/calls/findings-list";
import { PageHeader } from "@/components/shell/page-header";
import "@/components/runs/runs.css";

export const metadata: Metadata = { title: "Findings" };

export default function FindingsPage() {
  return (
    <>
      <PageHeader index="005" eyebrow="Results" title="Findings" description="Failures worth fixing, each with its receipt." />
      <FindingsList />
    </>
  );
}
