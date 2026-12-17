import type { Metadata } from "next";
import { AddAgentButton, AgentsList } from "@/components/agents/agents-list";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Agents" };

export default function AgentsPage() {
  return (
    <>
      <PageHeader
        index="001"
        eyebrow="Test"
        title="Agents"
        description="The voice agents and chatbots you point Heckle at."
        actions={<AddAgentButton />}
      />
      <AgentsList />
    </>
  );
}
