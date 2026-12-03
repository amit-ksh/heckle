import type { Metadata } from "next";
import { Button } from "@heckle/ui";
import Link from "next/link";
import { AgentsList } from "@/components/agents/agents-list";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Agents" };

export default function AgentsPage() {
  return (
    <>
      <PageHeader
        index="001"
        eyebrow="Test"
        title="Agents"
        description="The voice agents you point Heckle at."
        actions={
          <Button as={Link} href="/agents/new" variant="primary" icon="plus">
            Add an agent
          </Button>
        }
      />
      <AgentsList />
    </>
  );
}
