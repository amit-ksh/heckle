"""Create and read workspace CI checks."""

import html
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Request
from pydantic import Field, StringConstraints
from sqlalchemy import select

from heckle.api import schemas as s
from heckle.api.agents import latest_versions
from heckle.api.auth import CiContext
from heckle.api.call_data import call_views
from heckle.api.common import lock_workspace, require
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, ErrorBody, errors, missing
from heckle.api.evidence import locked_replay, locked_source_calls
from heckle.api.permissions import require_feature, require_permission
from heckle.api.runs import admit, estimate_run, queue_run
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.ci import CiStatus, CiTestResult, check_result, run_url
from heckle.domain.repo import (
    AgentRepository,
    CallRepository,
    RunRepository,
    WorkspaceScopedRepository,
)

router = APIRouter(prefix="/ci/checks", tags=["ci"], responses=errors(401, 403, 404, 422, 503))
CiMetadata = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]


class CiCheckCreate(s.Input):
    agent_id: s.Id
    locked_test_ids: list[s.Id] | None = Field(default=None, min_length=1)
    commit_sha: CiMetadata | None = None
    ref: CiMetadata | None = None
    repo: CiMetadata | None = None
    pr_number: Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)] | None = None
    budget_cents: s.Money | None = None


class CiCheckQueued(s.Output):
    id: s.Id
    status: Literal["queued"] = "queued"
    run_id: s.Id
    details_url: str


class CiCheckRefused(s.Output):
    id: s.Id
    status: Literal["error"] = "error"
    run_id: None = None
    details_url: None = None
    reason: ErrorBody


class CiCheckView(s.Output):
    id: s.Id
    status: CiStatus
    run_id: s.Id | None
    results: list[CiTestResult]
    actual_cost_cents: int
    details_url: str | None
    summary_markdown: str
    reason: ErrorBody | None


def submission(row: m.CiCheck, settings: Settings) -> CiCheckQueued | CiCheckRefused:
    if row.run_id is None:
        return CiCheckRefused(id=row.id, reason=ErrorBody.model_validate(row.refusal))
    return CiCheckQueued(id=row.id, run_id=row.run_id, details_url=run_url(settings, row.run_id))


@router.post("", operation_id="createCiCheck", status_code=202)
async def create_ci_check(
    body: CiCheckCreate,
    request: Request,
    session: Session,
    ctx: CiContext,
    idempotency_key: Annotated[str | None, Header(min_length=1, max_length=255)] = None,
) -> CiCheckQueued | CiCheckRefused:
    require_permission(ctx.role, "test")
    require_feature(ctx.features, "ci_gate")
    workspace = await lock_workspace(session, ctx)
    settings: Settings = request.app.state.settings
    repo = WorkspaceScopedRepository(session, workspace.id, m.CiCheck)
    if idempotency_key:
        previous = await repo.page(None, 1, m.CiCheck.idempotency_key == idempotency_key)
        if previous:
            return submission(previous[0], settings)

    agent = await require(AgentRepository(session, workspace.id), body.agent_id)
    version = (await latest_versions(session, ctx, [agent.id])).get(agent.id)
    if version is None:
        raise missing("Agent version")
    sources = locked_source_calls(workspace.id, agent.id).subquery()
    selected_ids = set(body.locked_test_ids or ())
    query = (
        select(m.LockedTest, m.Call)
        .join(sources, sources.c.finding_id == m.LockedTest.source_finding_id)
        .join(m.Call, m.Call.id == sources.c.call_id)
        .where(
            m.LockedTest.workspace_id == workspace.id,
            m.LockedTest.deleted_at.is_(None),
            m.Call.workspace_id == workspace.id,
        )
        .order_by(m.LockedTest.created_at, m.LockedTest.id)
    )
    if selected_ids:
        query = query.where(m.LockedTest.id.in_(selected_ids))
    rows = (await session.execute(query)).all()
    if selected_ids - {locked.id for locked, _ in rows}:
        raise missing("Locked test")

    refusal = None
    run = None
    if not rows:
        refusal = ErrorBody(
            code="no_locked_tests", message="This agent has no locked tests.", details={}
        )
    else:
        scenarios, snapshots, durations, replays = [], [], [], []
        for locked, before in rows:
            scenario, snapshot, duration = await locked_replay(session, ctx, locked, before)
            snapshot["locked_test_id"] = locked.id
            scenarios.append(scenario)
            snapshots.append(snapshot)
            durations.append(duration)
            replays.append((locked.id, before.id))
        estimate = estimate_run(settings, durations, body.budget_cents or 0, agent.channel)
        if body.budget_cents is None:
            estimate.budget_cents = estimate.estimated_cost_cents
        try:
            await admit(session, workspace, agent, estimate, settings, ctx.plan, durations)
        except ApiError as exc:
            refusal = exc.body
        else:
            run = await queue_run(
                session,
                request,
                agent,
                version,
                scenarios,
                estimate,
                gauntlet_id=None,
                max_duration_ms=max(durations),
                snapshots=snapshots,
                replays=replays,
            )

    row = await repo.add(
        agent_id=agent.id,
        run_id=run.id if run else None,
        idempotency_key=idempotency_key,
        commit_sha=body.commit_sha,
        ref=body.ref,
        repo=body.repo,
        pr_number=body.pr_number,
        refusal=refusal.model_dump(mode="json") if refusal else None,
    )
    return submission(row, settings)


def markdown_text(value: str) -> str:
    return re.sub(
        r"([\\`*_{}\[\]()#+.!|~-])", r"\\\1", html.escape(" ".join(value.split()))
    ).replace("@", "&#64;")


@router.get("/{id}", operation_id="getCiCheck")
async def get_ci_check(id: s.Id, request: Request, session: Session, ctx: CiContext) -> CiCheckView:
    require_feature(ctx.features, "ci_gate")
    row = await require(WorkspaceScopedRepository(session, ctx.workspace_id, m.CiCheck), id)
    settings: Settings = request.app.state.settings
    cost = 0
    url = None
    results: list[CiTestResult] = []
    reason: ErrorBody | None
    status: CiStatus
    if row.run_id is None:
        status, reason = "error", ErrorBody.model_validate(row.refusal)
    else:
        run = await require(RunRepository(session, ctx.workspace_id), row.run_id)
        calls = await CallRepository(session, ctx.workspace_id).list(m.Call.run_id == row.run_id)
        views = await call_views(session, ctx.workspace_id, calls) if run.status == "done" else []
        status, results, reason = check_result(run, calls, views)
        cost = round(run.actual_cost * 100)
        url = run_url(settings, row.run_id)
    summary = [f"## Heckle CI check: {status}"]
    if reason:
        summary.append(f"**{markdown_text(reason.code)}**: {markdown_text(reason.message)}")
    for result in results:
        line = f"- **{result.status.capitalize()}**: {markdown_text(result.title)}"
        if result.receipt_headline:
            line += f" - {markdown_text(result.receipt_headline)}"
        summary.append(line)
    summary.append(f"Cost: ${cost / 100:.2f}")
    if url:
        summary.append(f"[View the run](<{url}>)")
    return CiCheckView(
        id=row.id,
        status=status,
        run_id=row.run_id,
        results=results,
        actual_cost_cents=cost,
        details_url=url,
        summary_markdown="\n\n".join(summary) + "\n",
        reason=reason,
    )
