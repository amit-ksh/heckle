import type { Metadata } from "next";
import { LockedList } from "@/components/calls/locked-list";
import { PageHeader } from "@/components/shell/page-header";
import "@/components/runs/runs.css";

export const metadata: Metadata = { title: "Locked tests" };

export default function LockedTestsPage() {
  return (
    <>
      <PageHeader index="006" eyebrow="Results" title="Locked tests" description="Failures you turned into regression tests." />
      <LockedList />
    </>
  );
}
