import type { Metadata } from "next";
import { NewAgentFlow } from "@/components/agents/new-agent-flow";
import { PageHeader } from "@/components/shell/page-header";

export const metadata: Metadata = { title: "Add an agent" };

export default function NewAgentPage() {
  return (
    <>
      <PageHeader index="001" eyebrow="Test" title="Add an agent" description="Point Heckle at a phone number or a chatbot endpoint, confirm you may test it, then send one test call or message." />
      <NewAgentFlow />
    </>
  );
}
