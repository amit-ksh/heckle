import type { Metadata } from "next";
import { PublicReport } from "@/components/public/public-report";
import { API_URL } from "@/lib/api/client";

type Params = { params: Promise<{ token: string }> };

const FALLBACK = { title: "Heckle report card", description: "See how a voice agent held up against Heckle's callers, with receipts for every failure." };

/** Link previews: the title and description come from the report card when the API is reachable. */
export async function generateMetadata({ params }: Params): Promise<Metadata> {
  const { token } = await params;
  let title: string = FALLBACK.title;
  let description: string = FALLBACK.description;
  try {
    const res = await fetch(`${API_URL}/r/${encodeURIComponent(token)}`, { next: { revalidate: 300 } });
    if (res.ok) {
      const r = (await res.json()) as { agent_name: string; pass_rate: number | null; claims: { contradicted: number } };
      title = `${r.agent_name} · Heckle report card`;
      const pass = r.pass_rate == null ? "" : `${Math.round(r.pass_rate * 100)}% pass rate. `;
      description = `${pass}${r.claims.contradicted} contradicted ${r.claims.contradicted === 1 ? "claim" : "claims"}, each with a receipt. Heckle your own agent.`;
    }
  } catch {
    /* API unreachable (or mock mode): keep the generic preview */
  }
  return { title, description, openGraph: { title, description, type: "article" }, twitter: { card: "summary", title, description } };
}

export default async function ReportPage({ params }: Params) {
  const { token } = await params;
  return <PublicReport token={token} />;
}
