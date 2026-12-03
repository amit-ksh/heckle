import type { Metadata } from "next";
import Link from "next/link";
import { CallDetail } from "@/components/calls/call-detail";
import "@/components/runs/runs.css";

export const metadata: Metadata = { title: "Call" };

export default async function CallPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string; callId: string }>;
  searchParams: Promise<{ receipt?: string }>;
}) {
  const { id, callId } = await params;
  const { receipt } = await searchParams;
  return (
    <div className="rv">
      <p className="rv__crumb hk-mono">
        <Link href="/runs">Runs</Link>
        {" / "}
        <Link href={`/runs/${id}`}>Run</Link>
        {" / Call"}
      </p>
      <CallDetail callId={callId} initialReceiptId={receipt} />
    </div>
  );
}
