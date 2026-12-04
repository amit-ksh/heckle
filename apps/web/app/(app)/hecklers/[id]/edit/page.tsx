import type { Metadata } from "next";
import { HecklerBuilder } from "@/components/hecklers/heckler-builder";

export const metadata: Metadata = { title: "Edit heckler" };

export default async function EditHecklerPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <HecklerBuilder id={id} />;
}
