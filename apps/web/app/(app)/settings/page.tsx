import type { Metadata } from "next";
import { EmptyState } from "@/components/shell/empty-state";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsPage() {
  return (
    <>
      <PageHeader index="008" eyebrow="Workspace" title="Settings" description="Workspace, members and billing." />
      <EmptyState
        icon="settings"
        title="Settings are on the way"
        body="Workspace name, members and usage limits will live here."
      />
    </>
  );
}
