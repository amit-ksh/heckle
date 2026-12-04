"""Evaluate the production judge against labelled transcripts and recorded responses."""

import argparse
import asyncio
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, TypeAdapter

from heckle.core.config import Settings
from heckle.domain.models import ClaimOutcome, VerdictOutcome
from heckle.gateway.events import Event
from heckle.judge.analysis import analyse_events, validate_receipt
from heckle.llm import FakeLLMClient, LLMClient, create_llm_client

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "judge_fixtures" / "t1.json"


class ExpectedClaim(BaseModel):
    turn_id: str
    quote: str
    outcome: ClaimOutcome


class Fixture(BaseModel):
    id: str
    persona: str
    agent_bug: bool | None
    connected: bool
    scenario: dict[str, object]
    events: list[Event]
    verdicts: dict[str, VerdictOutcome]
    claims: list[ExpectedClaim]
    recorded: dict[str, dict[str, Any]]


class Replay(FakeLLMClient):
    def __init__(self, recorded: dict[str, dict[str, Any]]) -> None:
        super().__init__("")
        self.recorded = recorded

    async def structured[T: BaseModel](
        self, prompt: str, schema: type[T], *, system: str = ""
    ) -> T:
        return schema.model_validate(self.recorded[schema.__name__])


@dataclass
class EvalReport:
    matches: int = 0
    total: int = 0
    false_contradicted: int = 0
    missing_bug_receipts: list[str] = field(default_factory=list)
    confusion: dict[str, Counter[tuple[str, str]]] = field(
        default_factory=lambda: defaultdict(Counter)
    )

    @property
    def agreement(self) -> float:
        return 100 * self.matches / self.total if self.total else 0.0


def load_fixtures() -> list[Fixture]:
    return TypeAdapter(list[Fixture]).validate_json(FIXTURES.read_bytes())


async def evaluate(fixtures: list[Fixture], llm: LLMClient | None = None) -> EvalReport:
    report = EvalReport()
    for case in fixtures:
        result = await analyse_events(
            case.events, llm if llm else Replay(case.recorded), scenario=case.scenario
        )
        report.matches += case.connected == result.connected
        report.total += 1
        actual: dict[str, VerdictOutcome] = {
            row.dimension: row.outcome for row in result.dimension_verdicts
        }
        actual["claim_truth"] = result.verdict
        for dimension in case.verdicts.keys() | actual.keys():
            expected = case.verdicts.get(dimension, "missing")
            observed = actual.get(dimension, "missing")
            report.confusion[dimension][expected, observed] += 1
            report.matches += expected == observed
            report.total += 1
        expected_claims = Counter((c.turn_id, c.quote, c.outcome.value) for c in case.claims)
        actual_claims = Counter(
            (c.source.turn_id, c.source.quote, c.outcome.value if c.outcome else "inconclusive")
            for c in result.claims
        )
        report.matches += (expected_claims & actual_claims).total()
        report.total += (expected_claims | actual_claims).total()
        report.false_contradicted += sum(
            count
            for (_, _, outcome), count in (actual_claims - expected_claims).items()
            if outcome == ClaimOutcome.CONTRADICTED
        )
        turns = {turn.id: turn for turn in result.transcript}
        if case.agent_bug and not any(
            claim.outcome == ClaimOutcome.CONTRADICTED
            and claim.receipt_valid
            and validate_receipt([claim.source, *claim.evidence], turns)
            for claim in result.claims
        ):
            report.missing_bug_receipts.append(case.id)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="Run Gemini instead of replaying responses."
    )
    args = parser.parse_args()
    llm = None
    if args.live:
        settings = Settings(llm_provider="gemini")
        if not settings.gemini_api_key.get_secret_value():
            parser.error("--live requires GEMINI_API_KEY")
        llm = create_llm_client(settings)
    fixtures = load_fixtures()
    report = asyncio.run(evaluate(fixtures, llm))
    print(
        f"Agreement: {report.agreement:.1f}% "
        f"({report.matches}/{report.total}, {len(fixtures)} calls)"
    )
    print(f"False Contradicted: {report.false_contradicted}")
    print("Per-dimension confusion (expected -> observed):")
    for dimension, counts in sorted(report.confusion.items()):
        for (expected, observed), count in sorted(counts.items()):
            print(f"  {dimension}: {expected} -> {observed}: {count}")
    if report.missing_bug_receipts:
        print(
            "Bug-on calls missing a validated Contradicted receipt:",
            ", ".join(report.missing_bug_receipts),
        )
    if report.false_contradicted or report.missing_bug_receipts:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
