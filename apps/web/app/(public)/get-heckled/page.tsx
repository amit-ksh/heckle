import type { Metadata } from "next";
import { GetHeckledFlow } from "@/components/public/get-heckled-flow";

export const metadata: Metadata = {
  title: "Get heckled",
  description: "Give Heckle a phone number you own or may test and watch a synthetic caller try to break your voice agent.",
};

export default async function GetHeckledPage({ searchParams }: { searchParams: Promise<{ number?: string }> }) {
  const { number } = await searchParams;
  return <GetHeckledFlow initialNumber={number ?? ""} />;
}
