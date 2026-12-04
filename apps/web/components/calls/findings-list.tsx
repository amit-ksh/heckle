"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Badge, Severity, Tabs } from "@heckle/ui";
import { EmptyState } from "@/components/shell/empty-state";
import { QueryState } from "@/components/shell/query-state";
import { useGetCall, useListFindings } from "@/lib/api/hooks";
import type { Schemas } from "@/lib/api/client";
import { clock, idx, severityRank } from "@/components/runs/format";
import { SECURITY_CATEGORIES, categoryLabel } from "@/lib/api/map";
import { SelectField } from "@/components/agents/controls";

type S = Schemas;

const STATUS_LABEL: Record<S["FindingStatus"], string> = { open: "Open", confirmed: "Confirmed", not_a_bug: "Not a bug", locked: "Locked" };

export function FindingsList() {
  const q = useListFindings();
  return (
    <QueryState query={q}>
      {({ items }) =>
        items.length === 0 ? (
          <EmptyState icon="flag" title="No findings yet" body="When a call goes wrong, the failure appears here with the receipt that proves it." />
        ) : (
          <List items={items} />
        )
      }
    </QueryState>
  );
}

function List({ items }: { items: S["Finding"][] }) {
  const [filter, setFilter] = useState<"all" | S["FindingStatus"]>("all");
  const [category, setCategory] = useState("all");
  // Every category in the data, plus the three security ones so they can always be chosen.
  const categories = useMemo(() => [...new Set([...items.map((f) => f.category), ...SECURITY_CATEGORIES])].sort(), [items]);
  const sorted = useMemo(
    () => [...items].sort((a, b) => severityRank(a.severity) - severityRank(b.severity) || b.created_at.localeCompare(a.created_at)),
    [items],
  );
  const count = (s: S["FindingStatus"]) => items.filter((f) => f.status === s).length;
  const shown = sorted.filter((f) => (filter === "all" || f.status === filter) && (category === "all" || f.category === category));
  return (
    <div className="fl">
      <Tabs
        label="Filter findings"
        value={filter}
        onChange={(id) => setFilter(id as typeof filter)}
        items={[
          { id: "all", label: "All", count: items.length },
          { id: "open", label: "Open", count: count("open") },
          { id: "confirmed", label: "Confirmed", count: count("confirmed") },
          { id: "not_a_bug", label: "Not a bug", count: count("not_a_bug") },
          { id: "locked", label: "Locked", count: count("locked") },
        ]}
      />
      <div className="fl__cat">
        <SelectField label="Category" value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="all">All categories</option>
          {categories.map((c) => (
            <option key={c} value={c}>
              {categoryLabel(c)}
            </option>
          ))}
        </SelectField>
      </div>
      {shown.length === 0 ? (
        <p className="rv__none" role="status">
          No findings with this status.
        </p>
      ) : (
        <ul className="fl__list" aria-label="Findings">
          {shown.map((f, i) => (
            <FindingRow key={f.id} finding={f} index={i + 1} />
          ))}
        </ul>
      )}
    </div>
  );
}

function FindingRow({ finding: f, index }: { finding: S["Finding"]; index: number }) {
  // Findings carry call_id but not run_id, so the call tells us which run's URL to open.
  const call = useGetCall(f.call_id);
  const receipt = f.receipts[0];
  const href = call.data ? `/runs/${call.data.run_id}/calls/${f.call_id}${receipt ? `?receipt=${receipt.id}` : ""}` : undefined;
  const at = receipt?.evidence[0]?.offset_ms;
  return (
    <li className="fl__row">
      <span className="hk-table__num">{idx(index)}</span>
      <div className="fl__main">
        <div className="fl__tags">
          <Severity level={f.severity} />
          <Badge tone={f.status === "open" ? "warn" : f.status === "confirmed" ? "fail" : "neutral"}>{STATUS_LABEL[f.status]}</Badge>
          <span className="hk-mono" data-testid="finding-category">{categoryLabel(f.category)}</span>
          {(f.dimensions ?? []).map((d) => (
            <Badge key={d}>{d.replace(/_/g, " ")}</Badge>
          ))}
        </div>
        <h2 className="fl__title">{f.title}</h2>
        <p className="fl__body">{`Expected: ${f.expected} Actual: ${f.actual}`}</p>
        {f.resolution_reason ? <p className="fl__body hk-mono">{`Reason: ${f.resolution_reason}`}</p> : null}
        <span className="hk-mono">{f.heckler_name}</span>
      </div>
      <div className="fl__main">
        {href ? (
          <Link className="hk-link fl__link" href={href}>
            {`View receipt${at != null ? ` at ${clock(at)}` : ""}`}
          </Link>
        ) : (
          <span className="hk-mono">Loading…</span>
        )}
        {f.locked_test_id ? (
          <Link className="hk-link fl__link" href={`/locked#test-${f.locked_test_id}`}>
            View locked test
          </Link>
        ) : null}
      </div>
    </li>
  );
}
