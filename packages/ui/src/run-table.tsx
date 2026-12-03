"use client";

import type { RunTableProps } from "./types";
import { LiveStatus } from "./primitives";
import { Verdict } from "./verdict";
import { cx } from "./utils";

const COLS = ["#", "Scenario", "Status", "Verdict", "Claims", "Length"];
const COLS_COMPACT = ["#", "Scenario", "Status", "Verdict", "Length"];

export function RunTable({ rows = [], compact, onSelect, className }: RunTableProps) {
  return (
    <div className={cx("hk-table-wrap", className)}>
      <table className="hk-table">
        <thead>
          <tr>
            {(compact ? COLS_COMPACT : COLS).map((c) => (
              <th key={c} scope="col">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr
              key={i}
              tabIndex={0}
              className={r.selected ? "is-selected" : undefined}
              aria-selected={onSelect ? !!r.selected : undefined}
              onClick={onSelect ? () => onSelect(r, i) : undefined}
              onKeyDown={
                onSelect
                  ? (e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onSelect(r, i);
                      }
                    }
                  : undefined
              }
            >
              <td className="hk-table__num">{String(i + 1).padStart(3, "0")}</td>
              <td className="hk-table__wrap">
                <span className="hk-table__scn">{r.scenario}</span>
                <span className="hk-table__sub">{r.heckler}</span>
              </td>
              <td>
                <LiveStatus state={r.status} />
              </td>
              <td>{r.verdict ? <Verdict outcome={r.verdict} /> : <span className="hk-mono">{"—"}</span>}</td>
              {compact ? null : <td className="hk-mono hk-table__claims">{r.claims || "—"}</td>}
              <td className="hk-mono">{r.length || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
