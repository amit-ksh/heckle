"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { NumberedCard } from "@heckle/ui";
import { EmptyState } from "@/components/shell/empty-state";
import { qk } from "@/lib/api/hooks";
import type { Schemas } from "@/lib/api/client";
import { clock, idx } from "@/components/runs/format";

/**
 * The contract has no "list locked tests" operation yet, so this only shows tests locked in this
 * browser session (written to the cache by the lock flow). Once a list operation exists, swap the queryFn.
 */
export function LockedList() {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: qk.lockedTests,
    queryFn: () => qc.getQueryData<Schemas["LockedTest"][]>(qk.lockedTests) ?? [],
    staleTime: Infinity,
  });
  const items = q.data ?? [];
  if (items.length === 0) {
    return (
      <>
        <EmptyState
          icon="lock"
          title="No locked tests yet"
          body="Lock a finding to keep its heckler and failing moment as a test you can rerun after every fix."
          action={{ label: "See findings", href: "/findings" }}
        />
        <p className="hk-mono live-note">Locked tests from earlier sessions can&apos;t be listed until the API offers a list operation.</p>
      </>
    );
  }
  return (
    <>
      <ul className="cards" aria-label="Locked tests">
        {items.map((t) => (
          <li key={t.id}>
            <NumberedCard index={idx(t.number ?? 0)} eyebrow="Locked test" icon="lock" title={t.scenario.title} meta={<span className="hk-mono">{t.heckler_name}</span>}>
              {t.failing_moment.evidence[0] ? `“${t.failing_moment.evidence[0].quote}” at ${clock(t.failing_moment.evidence[0].offset_ms)}` : "Failing moment recorded."}
            </NumberedCard>
          </li>
        ))}
      </ul>
      <p className="hk-mono live-note">Showing tests locked in this session. The API has no list operation yet.</p>
    </>
  );
}
