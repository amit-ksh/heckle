import type { Metadata } from "next";
import { EmptyState } from "@/components/shell/empty-state";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Locked tests" };

export default function LockedtestsPage() {
  return (
    <>
      <PageHeader index="006" eyebrow="Results" title="Locked tests" description="Failures you turned into regression tests." />
      <EmptyState
        icon="lock"
        title="No locked tests yet"
        body="Lock a finding to keep its heckler and failing moment as a test you can rerun after every fix."
        action={{ label: "See findings", href: "/findings" }}
      />
    </>
  );
}
