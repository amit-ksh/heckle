"""Summarize a CI run from the same validated evidence as the run view."""

from typing import Literal

from heckle.api import schemas as s
from heckle.api.errors import ErrorBody
from heckle.core.config import Settings
from heckle.domain import models as m

type CiStatus = Literal["queued", "running", "passed", "failed", "error"]


class CiTestResult(s.Output):
    locked_test_id: s.Id
    title: str
    status: Literal["passed", "regressed"]
    receipt_headline: str | None


def run_url(settings: Settings, run_id: str) -> str:
    return f"{settings.public_web_url.rstrip('/')}/runs/{run_id}"


def receipt_headline(call: s.Call) -> str | None:
    return next(
        (
            verdict.receipt.evidence[0].quote
            for verdict in call.verdicts
            if verdict.outcome == m.VerdictOutcome.FAIL
            and verdict.receipt
            and verdict.receipt.validated
        ),
        None,
    )


def check_result(
    run: m.Run, calls: list[m.Call], views: list[s.Call]
) -> tuple[CiStatus, list[CiTestResult], ErrorBody | None]:
    if run.status in ("queued", "running", "judging"):
        return ("queued" if run.status == "queued" else "running"), [], None
    if run.status == "cancelled":
        return (
            "error",
            [],
            ErrorBody(code="cancelled", message="The CI run was cancelled.", details={}),
        )

    results = []
    reasons = []
    locked_ids = {call.id: call.scenario_snapshot["locked_test_id"] for call in calls}
    for call in views:
        if call.status != m.CallStatus.DONE:
            reasons.append(
                ErrorBody(
                    code=call.status.value,
                    message=(
                        f"{call.scenario_title}: the call did not complete ({call.status.value})."
                    ),
                    details={"locked_test_id": locked_ids[call.id]},
                )
            )
        elif call.verdict in (m.VerdictOutcome.PASS, m.VerdictOutcome.FAIL):
            failed = call.verdict == m.VerdictOutcome.FAIL
            results.append(
                CiTestResult(
                    locked_test_id=locked_ids[call.id],
                    title=call.scenario_title,
                    status="regressed" if failed else "passed",
                    receipt_headline=receipt_headline(call) if failed else None,
                )
            )
        else:
            reasons.append(
                ErrorBody(
                    code="inconclusive",
                    message=f"{call.scenario_title}: the call could not be scored.",
                    details={"locked_test_id": locked_ids[call.id]},
                )
            )
    if reasons:
        return "error", results, reasons[0]
    return (
        ("failed" if any(result.status == "regressed" for result in results) else "passed"),
        results,
        None,
    )
