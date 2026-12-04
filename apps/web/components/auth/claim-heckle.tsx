"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef } from "react";
import { Button, Icon, JudgingLoader } from "@heckle/ui";
import { ApiError } from "@/lib/api/client";
import { useClaimPublicHeckle } from "@/lib/api/hooks";
import { PageHeader } from "@/components/shell/page-header";

/**
 * Landing page after sign-up from a public heckle: redeems the sign-up token once, then opens the
 * claimed report. Without both params there is nothing to claim, so it goes to the runs list.
 */
export function ClaimHeckle() {
  const params = useSearchParams();
  const router = useRouter();
  const token = params.get("claim");
  const heckleId = params.get("heckle");
  const claim = useClaimPublicHeckle(heckleId ?? "");
  const started = useRef(false);

  const run = () => {
    if (!token) return;
    claim.mutate({ signup_token: token }, { onSuccess: (report) => router.replace(`/runs/${report.run_id}`) });
  };

  useEffect(() => {
    if (!token || !heckleId) {
      router.replace("/runs");
      return;
    }
    if (started.current) return;
    started.current = true;
    run();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- claim once per mount
  }, []);

  return (
    <>
      <PageHeader eyebrow="Your heckle" title="Claiming your report" description="Moving the call you just ran into your workspace." />
      {claim.isError ? (
        <div className="stack" data-testid="claim-error">
          <div className="notice notice--error" role="alert">
            <Icon name="alert" size={16} />
            <p>{claim.error instanceof ApiError ? claim.error.message : "Couldn't claim your report. Check your connection and try again."}</p>
          </div>
          <div className="row">
            <Button variant="secondary" onClick={run}>
              Try again
            </Button>
            <Button as={Link} href="/runs" variant="ghost">
              Go to runs
            </Button>
          </div>
        </div>
      ) : (
        <div className="progress" role="status" data-testid="claim-progress">
          <JudgingLoader label="Claiming your report…" index="001" />
        </div>
      )}
    </>
  );
}
