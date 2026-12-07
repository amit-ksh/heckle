import type { Metadata } from "next";
import { ImportDetail } from "@/components/imports/import-detail";

export const metadata: Metadata = { title: "Imported call" };

export default async function ImportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ImportDetail id={id} />;
}
