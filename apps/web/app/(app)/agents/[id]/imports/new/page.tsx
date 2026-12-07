import type { Metadata } from "next";
import { NewImport } from "@/components/imports/new-import";

export const metadata: Metadata = { title: "Import a call" };

export default async function NewImportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <NewImport agentId={id} />;
}
