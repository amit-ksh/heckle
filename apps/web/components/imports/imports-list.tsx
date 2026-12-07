"use client";

import Link from "next/link";
import { Badge, Button, Verdict, type Outcome } from "@heckle/ui";
import { ApiError } from "@/lib/api/client";
import { useListCallImports } from "@/lib/api/hooks";
import { usePermissions } from "@/lib/auth/permissions";
import { TERMINAL_CALL } from "@/components/runs/format";
import "@/components/agents/agents.css";

const when = (iso: string) => new Date(iso).toISOString().slice(0, 10);

/** The agent page's "Imported calls" section: the list, and the "Import a call" action. */
export function ImportsList({ agentId }: { agentId: string }) {
  const q = useListCallImports(agentId);
  const { can, why } = usePermissions();
  return (
    <div className="stack">
      {q.isPending ? (
        <p className="muted" role="status">Loading imports…</p>
      ) : q.isError ? (
        <p className="hk-field__error" role="alert">{q.error instanceof ApiError ? q.error.message : "Couldn't load imported calls."}</p>
      ) : q.data.items.length ? (
        <ul className="plain-list" aria-label="Imported calls">
          {q.data.items.map((c) => (
            <li key={c.id} data-testid="import-row">
              <Link href={`/imports/${c.id}`}>{c.scenario_title}</Link>
              <span className="muted hk-mono">{when(c.created_at)}</span>
              {TERMINAL_CALL.includes(c.status) ? c.verdict ? <Verdict outcome={c.verdict as Outcome} /> : <Badge>{c.status.replace(/_/g, " ")}</Badge> : <Badge tone="warn">Judging</Badge>}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">No imported calls yet. Paste a real transcript to check what your agent said.</p>
      )}
      <div>
        {can("tester") ? (
          <Button as={Link} href={`/agents/${agentId}/imports/new`} variant="secondary" icon="plus">
            Import a call
          </Button>
        ) : (
          <Button variant="secondary" icon="plus" disabled title={why("tester")}>
            Import a call
          </Button>
        )}
      </div>
    </div>
  );
}
