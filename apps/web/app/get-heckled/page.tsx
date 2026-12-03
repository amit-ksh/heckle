import type { Metadata } from "next";
import { Eyebrow, Field } from "@heckle/ui";

export const metadata: Metadata = { title: "Get heckled" };

export default async function GetHeckledPage({ searchParams }: { searchParams: Promise<{ number?: string }> }) {
  const { number } = await searchParams;
  return (
    <main className="page">
      <Eyebrow index="001">Get heckled</Eyebrow>
      <h1 className="page__title">Get heckled in 30 seconds.</h1>
      <p className="page__lede">The full flow is coming. For now, tell us which phone to call. Heckle only calls numbers you own or have permission to test.</p>
      <Field label="Your number" mono type="tel" name="number" autoComplete="tel" placeholder="+1 415 555 0142" defaultValue={number ?? ""} />
    </main>
  );
}
