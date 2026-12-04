import type { Metadata } from "next";
import { HecklerBuilder } from "@/components/hecklers/heckler-builder";

export const metadata: Metadata = { title: "New heckler" };

export default function NewHecklerPage() {
  return <HecklerBuilder />;
}
