import type { Metadata } from "next";
import { GauntletEditor } from "@/components/gauntlets/gauntlet-editor";

export const metadata: Metadata = { title: "Gauntlet" };

export default async function GauntletPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <GauntletEditor id={id} />;
}
