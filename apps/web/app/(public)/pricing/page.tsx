import type { Metadata } from "next";
import { AuthProvider } from "@/components/auth/auth-provider";
import { PricingTable } from "@/components/billing/pricing-table";
import { CLERK_KEY } from "@/lib/auth/config";

export const metadata: Metadata = { title: "Pricing" };

export default function PricingPage() {
  const table = <PricingTable signedOut />;
  return (
    <main className="pub pub--wide" id="main">
      <header className="pub__head">
        <p className="hk-mono pub__eyebrow">Pricing</p>
        <h1 className="pub__title">Pay for the calls you heckle</h1>
        <p className="pub__lede">
          Every plan includes a monthly allowance of call credits. One credit is one heckled minute, and simulated calls are free. When you run out, runs are refused with a clear reason, never billed as a surprise.
        </p>
      </header>
      {CLERK_KEY ? <AuthProvider>{table}</AuthProvider> : table}
    </main>
  );
}
