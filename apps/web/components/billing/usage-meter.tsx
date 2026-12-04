"use client";

import Link from "next/link";
import { Skeleton } from "@heckle/ui";
import { useGetWorkspaceUsage } from "@/lib/api/hooks";
import { PLAN_LABEL } from "@/lib/billing/plans";
import "./billing.css";

export const resetLabel = (iso: string) => new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

/** Credits left this month: a bar plus words, so status is never colour alone. */
export function UsageMeter({ compact = false }: { compact?: boolean }) {
  const q = useGetWorkspaceUsage();
  if (q.isPending) return <Skeleton height={compact ? 36 : 56} />;
  if (q.isError) return <p className="um__note" role="alert">Couldn&apos;t load usage.</p>;
  const u = q.data;
  const pct = u.credits_granted > 0 ? Math.min(100, Math.round((u.credits_used / u.credits_granted) * 100)) : 100;
  const low = u.credits_remaining <= Math.max(1, Math.round(u.credits_granted * 0.1));
  const body = (
    <>
      <div className="um__row">
        <span className="um__plan hk-mono">{PLAN_LABEL[u.plan]}</span>
        <span className="um__count" data-testid="credits-remaining">
          <b>{u.credits_remaining}</b> of {u.credits_granted} min left{low ? " (low)" : ""}
        </span>
      </div>
      <div
        className={`um__bar${low ? " is-low" : ""}`}
        role="progressbar"
        aria-label="Call credits used this month"
        aria-valuemin={0}
        aria-valuemax={u.credits_granted}
        aria-valuenow={u.credits_used}
        aria-valuetext={`${u.credits_used} of ${u.credits_granted} credits used`}
      >
        <i style={{ width: `${pct}%` }} />
      </div>
      {compact ? null : <p className="um__note">Resets {resetLabel(u.reset_at)}. 1 credit is 1 heckled minute. Simulated calls are free.</p>}
    </>
  );
  return compact ? (
    <Link href="/settings#billing" className="um um--compact" data-testid="usage-meter">
      {body}
    </Link>
  ) : (
    <div className="um" data-testid="usage-meter">
      {body}
    </div>
  );
}
