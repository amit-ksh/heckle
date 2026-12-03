import type { Metadata } from "next";
import { FindingsView } from "@/components/pages/lists";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Findings" };

export default function FindingsPage() {
  return (
    <>
      <PageHeader index="005" eyebrow="Results" title="Findings" description="Failures worth fixing, each with its receipt." />
      <FindingsView />
    </>
  );
}
