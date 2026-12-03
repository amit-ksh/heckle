"""Append an offline or live analysis result to the PoC measurement CSV."""

import argparse
import csv
from math import ceil
from pathlib import Path

from heckle.domain.models import ClaimOutcome
from heckle.judge.analysis import Result


def _percentile(values: list[int], percentile: float) -> int | None:
    return sorted(values)[ceil(percentile * len(values)) - 1] if values else None


def append_result(output: Path, result: Result) -> None:
    row = {
        "call_id": result.call_id,
        "target": result.target,
        "persona": result.persona,
        "agent_bug": result.agent_bug,
        "connected": result.connected,
        "simulated": result.simulated,
        "duration_ms": result.duration_ms,
        "end_reason": result.end_reason,
        "agent_turns": sum(turn.speaker == "agent" for turn in result.transcript),
        "heckler_turns": sum(turn.speaker == "heckler" for turn in result.transcript),
        "interrupt_attempts": result.interrupt_attempts,
        "truth_changes": sum(event.type == "truth_change" for event in result.truth_ledger),
        "truth_change_correct": result.truth_change_correct,
        "claim_count": len(result.claims),
        "verdict": result.verdict.value,
        "receipt_validation_pass_rate": result.receipt_validation_pass_rate,
        "estimated_cost_usd": result.estimated_cost_usd,
    }
    for role in ("agent", "heckler"):
        samples = result.relay_latency_ms[role]
        row[f"{role}_relay_latency_p50_ms"] = _percentile(samples, 0.50)
        row[f"{role}_relay_latency_p95_ms"] = _percentile(samples, 0.95)
    for outcome in ClaimOutcome:
        row[outcome.value] = sum(claim.outcome == outcome for claim in result.claims)
    for tier in ("fast", "smart"):
        usage = result.estimated_usage[tier]
        row[f"{tier}_input_tokens_estimate"] = usage.input_tokens
        row[f"{tier}_output_tokens_estimate"] = usage.output_tokens
    output.parent.mkdir(parents=True, exist_ok=True)
    write_header = not output.exists() or output.stat().st_size == 0
    with output.open("a", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=list(row))
        if write_header:
            writer.writeheader()
        writer.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("--output", type=Path, default=Path("runs/poc-results.csv"))
    args = parser.parse_args()
    append_result(args.output, Result.model_validate_json(args.result.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
