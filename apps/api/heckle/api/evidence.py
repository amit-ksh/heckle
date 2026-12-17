"""Calls, findings, locked tests, verification, and public report cards."""

import secrets
from collections import Counter
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal, cast

import jwt
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import schemas as s
from heckle.api.auth import Context, RequestContext, permit
from heckle.api.call_data import (
    call_view,
    call_views,
    disclosure_in,
    signed_audio,
    verification_receipt,
)
from heckle.api.common import Cursor, Limit, lock_workspace, paginate, require
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.api.gauntlets import get_heckler, require_heckler_features, scenario_view
from heckle.api.permissions import require_feature
from heckle.api.report_data import report_evidence
from heckle.api.runs import admit, estimate_run, queue_run, run_view
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.repo import (
    AgentRepository,
    CallRepository,
    RunRepository,
    WorkspaceScopedRepository,
)
from heckle.evidence.pii import regex_values, replace_values
from heckle.gateway.relay import MAX_CALL_SECONDS
from heckle.storage import LOCAL_AUDIO_AUDIENCE, audio_content_type, local_audio_path
from heckle.workers.queue import enqueue

calls = APIRouter(tags=["calls"], responses=errors(401, 404, 422, 503))
findings = APIRouter(tags=["findings"], responses=errors(401, 404, 409, 422, 503))
verification = APIRouter(tags=["verification"], responses=errors(401, 403, 404, 409, 422, 429, 503))
workspace_stats = APIRouter(tags=["workspace"], responses=errors(401, 422, 503))
reports = APIRouter(tags=["reportCards"], responses=errors(404, 422))


@calls.get("/audio/{token}", include_in_schema=False)
async def local_audio(token: str, request: Request) -> FileResponse:
    settings: Settings = request.app.state.settings
    secret = settings.relay_token_secret.get_secret_value()
    if settings.environment != "dev" or not secret:
        raise missing("Audio")
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience=LOCAL_AUDIO_AUDIENCE,
            options={"require": ["exp", "sub"]},
        )
        path = local_audio_path(settings, claims["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise missing("Audio") from exc
    if not path.is_file():
        raise missing("Audio")
    return FileResponse(
        path,
        media_type=audio_content_type(path.name),
        headers={"Cache-Control": "private, no-store"},
    )


@calls.get("/calls/{id}", operation_id="getCall")
async def get_call(id: s.Id, request: Request, session: Session, ctx: Context) -> s.Call:
    row = await require(CallRepository(session, ctx.workspace_id), id)
    settings = cast(Settings, request.app.state.settings)
    admin = ctx.role == "admin"
    call = await call_view(session, row, settings, admin=admin)
    if admin or (row.status == m.CallStatus.DONE and not disclosure_in(call)):
        call.audio = signed_audio(settings, row.recording_key)
    if (
        row.recording_key is None
        and row.purged_at is None
        and not row.imported
        and row.status != m.CallStatus.VOICEMAIL
        and settings.telephony_mode == "twilio"
        and row.scenario_snapshot.get("channel", "voice") == "voice"
        and (settings.recordings_bucket or settings.environment == "dev")
    ):
        callbacks = await WorkspaceScopedRepository(session, ctx.workspace_id, m.CallEvent).page(
            None, 1, m.CallEvent.call_id == id, m.CallEvent.type == "twilio.recording.completed"
        )
        if callbacks and (sid := callbacks[0].payload.get("recording_sid")):
            # Old callbacks recorded the provider SID before the audio worker existed.
            with suppress(ApiError):
                await enqueue(
                    request.app.state.redis,
                    "store_recording",
                    ctx.workspace_id,
                    id,
                    sid,
                    callbacks[0].payload.get("recording_start"),
                    queue=request.app.state.queue_name,
                )
    return call


async def finding_view(
    session: AsyncSession,
    finding: m.Finding,
    settings: Settings | None = None,
    *,
    locked_test_id: str | None = None,
    admin: bool = False,
) -> s.Finding:
    workspace_id = finding.workspace_id
    row = await require(CallRepository(session, workspace_id), finding.call_id)
    call = await call_view(session, row, settings, admin=admin)
    run = await require(RunRepository(session, workspace_id), row.run_id)
    claim = next((claim for claim in call.claims if claim.id == finding.claim_id), None)
    verdict = next((verdict for verdict in call.verdicts if verdict.id == finding.verdict_id), None)
    receipts = [
        receipt
        for receipt in (
            claim.receipt if claim else None,
            verdict.receipt if verdict else None,
        )
        if receipt is not None and receipt.validated
    ]
    return s.Finding(
        id=finding.id,
        run_id=row.run_id,
        call_id=row.id,
        scenario_id=row.scenario_id,
        heckler_name=call.heckler_name,
        agent_version_id=run.agent_version_id,
        title=finding.category.replace("_", " ").capitalize(),
        category=finding.category,
        dimensions=finding.dimensions or [verdict.dimension if verdict else "claim_truth"],
        severity=finding.severity,
        status=finding.status,
        locked_test_id=locked_test_id,
        likely_cause=(
            (claim.reasoning if claim else verdict.explanation if verdict else "")
            if not admin and disclosure_in(call)
            else finding.likely_cause
        ),
        resolution_reason=None if not admin and disclosure_in(call) else finding.resolution_reason,
        expected=""
        if not admin and disclosure_in(call)
        else row.scenario_snapshot.get("expected_behaviour", ""),
        actual=claim.text if claim else (verdict.explanation if verdict else ""),
        receipts=receipts,
        created_at=finding.created_at,
    )


@findings.get("/findings", operation_id="listFindings")
async def list_findings(
    request: Request,
    session: Session,
    ctx: Context,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> s.Page[s.Finding]:
    rows = await WorkspaceScopedRepository(session, ctx.workspace_id, m.Finding).page(
        cursor, limit + 1
    )
    rows, next_cursor = paginate(rows, limit)
    locked = await WorkspaceScopedRepository(session, ctx.workspace_id, m.LockedTest).page(
        None,
        limit,
        m.LockedTest.source_finding_id.in_([row.id for row in rows]),
        m.LockedTest.deleted_at.is_(None),
    )
    by_finding = {row.source_finding_id: row.id for row in locked}
    items = [
        await finding_view(
            session,
            row,
            request.app.state.settings,
            locked_test_id=by_finding.get(row.id),
            admin=ctx.role == "admin",
        )
        for row in rows
    ]
    return s.Page[s.Finding](items=items, next_cursor=next_cursor)


@findings.patch(
    "/findings/{id}",
    operation_id="updateFinding",
    dependencies=[Depends(permit("test"))],
    responses=errors(403),
)
async def update_finding(
    id: s.Id,
    body: s.FindingUpdate,
    request: Request,
    session: Session,
    ctx: Context,
) -> s.Finding:
    if body.status == m.FindingStatus.NOT_A_BUG and body.reason is None:
        raise ApiError(
            422, "validation_error", "Provide a reason when marking a finding as not a bug"
        )
    row = await WorkspaceScopedRepository(session, ctx.workspace_id, m.Finding).update(
        id,
        status=body.status,
        resolution_reason=body.reason,
    )
    if row is None:
        raise missing("Finding")
    locked = await WorkspaceScopedRepository(session, ctx.workspace_id, m.LockedTest).page(
        None, 1, m.LockedTest.source_finding_id == id, m.LockedTest.deleted_at.is_(None)
    )
    return await finding_view(
        session,
        row,
        request.app.state.settings,
        locked_test_id=locked[0].id if locked else None,
        admin=ctx.role == "admin",
    )


def locked_view(row: m.LockedTest) -> s.LockedTest:
    return s.LockedTest(
        id=row.id,
        number=None,
        source_finding_id=row.source_finding_id,
        scenario=s.Scenario.model_validate(row.frozen_scenario),
        heckler_name=row.frozen_heckler["name"],
        identity=s.Identity.model_validate(row.frozen_identity),
        failing_moment=s.Receipt.model_validate(row.failing_moment),
        created_at=row.created_at,
    )


async def visible_locked_receipt(
    session: AsyncSession, row: m.LockedTest, *, admin: bool, settings: Settings | None = None
) -> s.Receipt:
    saved = s.Receipt.model_validate(row.failing_moment)
    finding = await require(
        WorkspaceScopedRepository(session, row.workspace_id, m.Finding), row.source_finding_id
    )
    view = await finding_view(session, finding, settings, admin=admin)
    for receipt in view.receipts:
        if receipt.id == saved.id:
            return receipt
    if not admin:
        saved.evidence = []
        saved.snippet = None
        saved.validated = False
    return saved


@findings.post(
    "/findings/{id}/lock",
    operation_id="lockFinding",
    dependencies=[Depends(permit("test"))],
    responses=errors(403),
    status_code=201,
)
async def lock_finding(id: s.Id, request: Request, session: Session, ctx: Context) -> s.LockedTest:
    await lock_workspace(session, ctx)
    findings_repo = WorkspaceScopedRepository(session, ctx.workspace_id, m.Finding)
    row = await findings_repo.get(id, lock=True)
    if row is None:
        raise missing("Finding")
    repo = WorkspaceScopedRepository(session, ctx.workspace_id, m.LockedTest)
    existing = await repo.page(
        None, 1, m.LockedTest.source_finding_id == id, m.LockedTest.deleted_at.is_(None)
    )
    settings: Settings = request.app.state.settings
    admin = ctx.role == "admin"
    if existing:
        row.status = m.FindingStatus.LOCKED
        locked = locked_view(existing[0])
        locked.failing_moment = await visible_locked_receipt(
            session, existing[0], admin=admin, settings=settings
        )
        return locked
    call = await require(CallRepository(session, ctx.workspace_id), row.call_id)
    if call.purged_at is not None:
        raise ApiError(409, "invalid_receipt", "The source evidence has expired")
    finding = await finding_view(session, row, admin=True)
    if not finding.receipts:
        raise ApiError(409, "invalid_receipt", "A validated receipt is required to lock a finding")
    scenario_id = (
        call.scenario_snapshot.get("drafted_scenario_id") if call.imported else call.scenario_id
    )
    if not scenario_id:
        raise ApiError(409, "draft_required", "Draft a scenario from the import before locking it")
    scenario = await require(
        WorkspaceScopedRepository(session, ctx.workspace_id, m.Scenario),
        scenario_id,
    )
    fields = scenario_view(scenario).model_dump(mode="json")
    if not call.imported:
        fields.update(
            {key: value for key, value in call.scenario_snapshot.items() if key in fields}
        )
    frozen = s.Scenario.model_validate(fields)
    heckler = await get_heckler(session, ctx.workspace_id, frozen.heckler_id, include_deleted=True)
    frozen_heckler = call.scenario_snapshot.get("heckler") or s.Heckler.model_validate(
        heckler
    ).model_dump(mode="json")
    if frozen.truth_facts:
        frozen_heckler = frozen_heckler | {
            "truth_facts": [fact.model_dump(mode="json") for fact in frozen.truth_facts]
        }
    saved = await repo.add(
        source_finding_id=id,
        frozen_scenario=frozen.model_dump(mode="json"),
        frozen_heckler=frozen_heckler,
        frozen_identity=frozen.identity.model_dump(mode="json"),
        failing_moment=finding.receipts[0].model_dump(mode="json"),
    )
    row.status = m.FindingStatus.LOCKED
    locked = locked_view(saved)
    locked.failing_moment = await visible_locked_receipt(
        session, saved, admin=admin, settings=settings
    )
    return locked


async def verification_view(
    session: AsyncSession,
    row: m.Verification,
    *,
    admin: bool = False,
    settings: Settings | None = None,
) -> s.Verification:
    locked = await require(
        WorkspaceScopedRepository(session, row.workspace_id, m.LockedTest),
        row.locked_test_id,
    )
    calls_repo = CallRepository(session, row.workspace_id)
    before = await require(calls_repo, row.before_call_id)
    after = await require(calls_repo, row.after_call_id)
    runs_repo = RunRepository(session, row.workspace_id)
    before_run = await require(runs_repo, before.run_id)
    after_run = await require(runs_repo, after.run_id)
    versions = WorkspaceScopedRepository(session, row.workspace_id, m.AgentVersion)
    before_version = await require(versions, before_run.agent_version_id)
    after_version = await require(versions, after_run.agent_version_id)
    after_call = await call_view(session, after, settings, admin=admin)
    after_receipt = verification_receipt(after_call)
    comparable = not before.imported and (
        before_run.judge_version == after_run.judge_version
        and before.scenario_id == after.scenario_id
        and all(
            before.scenario_snapshot.get(field) == after.scenario_snapshot.get(field)
            for field in (
                "heckler",
                "heckler_id",
                "identity",
                "goal",
                "pass_criteria",
                "fail_conditions",
            )
        )
    )
    return s.Verification(
        id=row.id,
        locked_test_id=row.locked_test_id,
        outcome=row.outcome,
        like_for_like=comparable,
        before=s.VerificationSide(
            call_id=before.id,
            run_id=before.run_id,
            run_number=before_run.number,
            agent_version_label=before_version.label,
            receipt=await visible_locked_receipt(session, locked, admin=admin, settings=settings)
            if locked.deleted_at is None
            else None,
        ),
        after=s.VerificationSide(
            call_id=after.id,
            run_id=after.run_id,
            run_number=after_run.number,
            agent_version_label=after_version.label,
            receipt=after_receipt,
        ),
        created_at=row.created_at,
    )


def locked_source_calls(workspace_id: str, agent_id: str) -> Select[str, str]:
    return (
        select(m.Finding.id.label("finding_id"), m.Call.id.label("call_id"))
        .join(m.Call, m.Call.id == m.Finding.call_id)
        .join(m.Run, m.Run.id == m.Call.run_id)
        .join(m.AgentVersion, m.AgentVersion.id == m.Run.agent_version_id)
        .where(
            m.Finding.workspace_id == workspace_id,
            m.Call.workspace_id == workspace_id,
            m.Run.workspace_id == workspace_id,
            m.AgentVersion.workspace_id == workspace_id,
            m.AgentVersion.agent_id == agent_id,
        )
    )


async def locked_replay(
    session: AsyncSession, ctx: RequestContext, locked: m.LockedTest, before: m.Call
) -> tuple[m.Scenario, dict[str, object], int]:
    frozen = locked_view(locked)
    scenario = await require(
        WorkspaceScopedRepository(session, ctx.workspace_id, m.Scenario),
        frozen.scenario.id if before.imported else before.scenario_id,
    )
    heckler = await get_heckler(
        session, ctx.workspace_id, frozen.scenario.heckler_id, include_deleted=True
    )
    require_heckler_features(ctx, heckler)
    if locked.frozen_heckler.get("category") == "security":
        require_feature(ctx.features, "security_pack")
    snapshot = frozen.scenario.model_dump(mode="json")
    snapshot.update(heckler_name=frozen.heckler_name, heckler=locked.frozen_heckler)
    duration = min(frozen.scenario.max_call_duration_ms, MAX_CALL_SECONDS * 1000)
    return scenario, snapshot, duration


@verification.get("/locked-tests", operation_id="listLockedTests")
async def list_locked_tests(
    request: Request,
    session: Session,
    ctx: Context,
    agent_id: s.Id | None = None,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> s.Page[s.LockedTest]:
    workspace_id = ctx.workspace_id
    repo = WorkspaceScopedRepository(session, workspace_id, m.LockedTest)
    filters = [m.LockedTest.deleted_at.is_(None)]
    if agent_id is not None:
        await require(AgentRepository(session, workspace_id), agent_id)
        filters.append(
            m.LockedTest.source_finding_id.in_(
                locked_source_calls(workspace_id, agent_id).with_only_columns(m.Finding.id)
            )
        )
    rows, next_cursor = paginate(await repo.page(cursor, limit + 1, *filters), limit)
    rank = func.row_number().over(
        partition_by=m.Verification.locked_test_id,
        order_by=(m.Verification.created_at.desc(), m.Verification.id.desc()),
    )
    ranked = (
        select(m.Verification.id, rank.label("rank"))
        .where(
            m.Verification.workspace_id == workspace_id,
            m.Verification.locked_test_id.in_([row.id for row in rows]),
        )
        .subquery()
    )
    latest = await session.scalars(
        select(m.Verification)
        .join(ranked, ranked.c.id == m.Verification.id)
        .where(m.Verification.workspace_id == workspace_id, ranked.c.rank == 1)
    )
    by_test = {row.locked_test_id: row for row in latest}
    items = []
    for row in rows:
        item = locked_view(row)
        item.failing_moment = await visible_locked_receipt(
            session, row, admin=ctx.role == "admin", settings=request.app.state.settings
        )
        if verification_row := by_test.get(row.id):
            item.latest_verification = await verification_view(
                session,
                verification_row,
                admin=ctx.role == "admin",
                settings=request.app.state.settings,
            )
        items.append(item)
    return s.Page[s.LockedTest](items=items, next_cursor=next_cursor)


@verification.delete(
    "/locked-tests/{id}",
    operation_id="deleteLockedTest",
    dependencies=[Depends(permit("test"))],
    status_code=204,
)
async def delete_locked_test(id: s.Id, session: Session, ctx: Context) -> Response:
    await lock_workspace(session, ctx)
    row = await require(WorkspaceScopedRepository(session, ctx.workspace_id, m.LockedTest), id)
    if row.deleted_at is None:
        row.deleted_at = datetime.now(UTC)
        row.failing_moment = {}
        finding = await require(
            WorkspaceScopedRepository(session, ctx.workspace_id, m.Finding), row.source_finding_id
        )
        if finding.status == m.FindingStatus.LOCKED:
            finding.status = m.FindingStatus.CONFIRMED
    return Response(status_code=204)


@verification.post(
    "/locked-tests/{id}/verify",
    operation_id="verifyLockedTest",
    dependencies=[Depends(permit("test"))],
    responses=errors(403),
    status_code=202,
)
async def verify_locked_test(
    id: s.Id,
    body: s.VerifyRequest,
    request: Request,
    session: Session,
    ctx: Context,
) -> s.Verification:
    settings = cast(Settings, request.app.state.settings)
    workspace = await lock_workspace(session, ctx)
    locked = await require(WorkspaceScopedRepository(session, workspace.id, m.LockedTest), id)
    if locked.deleted_at is not None:
        raise missing("Locked test")
    finding = await require(
        WorkspaceScopedRepository(session, workspace.id, m.Finding),
        locked.source_finding_id,
    )
    before = await require(CallRepository(session, workspace.id), finding.call_id)
    version = await require(
        WorkspaceScopedRepository(session, workspace.id, m.AgentVersion),
        body.agent_version_id,
    )
    before_run = await require(RunRepository(session, workspace.id), before.run_id)
    old_version = await require(
        WorkspaceScopedRepository(session, workspace.id, m.AgentVersion),
        before_run.agent_version_id,
    )
    if version.agent_id != old_version.agent_id or version.id == old_version.id:
        raise ApiError(422, "validation_error", "Choose a different version of the same agent")
    agent = await require(AgentRepository(session, workspace.id), version.agent_id)
    scenario, snapshot, duration = await locked_replay(session, ctx, locked, before)
    estimate = estimate_run(settings, [duration], body.budget_cents, agent.channel)
    await admit(session, workspace, agent, estimate, settings, ctx.plan, [duration])
    run = await queue_run(
        session,
        request,
        agent,
        version,
        [scenario],
        estimate,
        gauntlet_id=None,
        max_duration_ms=duration,
        snapshots=[snapshot],
    )
    after = await CallRepository(session, workspace.id).page(None, 1, m.Call.run_id == run.id)
    row = await WorkspaceScopedRepository(session, workspace.id, m.Verification).add(
        locked_test_id=id,
        before_call_id=before.id,
        after_call_id=after[0].id,
    )
    return await verification_view(session, row, admin=ctx.role == "admin", settings=settings)


@verification.get("/verifications/{id}", operation_id="getVerification")
async def get_verification(
    id: s.Id, request: Request, session: Session, ctx: Context
) -> s.Verification:
    row = await require(WorkspaceScopedRepository(session, ctx.workspace_id, m.Verification), id)
    return await verification_view(
        session, row, admin=ctx.role == "admin", settings=request.app.state.settings
    )


async def report_view(
    session: AsyncSession,
    row: m.ReportCard,
    *,
    receipts: list[s.Receipt] | None = None,
    settings: Settings | None = None,
) -> s.ReportCard:
    workspace_id = row.workspace_id
    run = await run_view(session, await require(RunRepository(session, workspace_id), row.run_id))
    call_ids = [call.id for call in run.calls]
    findings = await WorkspaceScopedRepository(session, workspace_id, m.Finding).list(
        m.Finding.call_id.in_(call_ids)
    )
    visible = row.visibility == "public"
    workspace = await session.get(m.Workspace, workspace_id)
    redact = (workspace is None or workspace.redact_report_cards) and (
        settings is None or settings.pii_redaction != "off"
    )
    calls = await CallRepository(session, workspace_id).list(m.Call.run_id == run.id)
    if receipts is None:
        views = await call_views(session, workspace_id, calls, settings)
        by_call = {
            call.id: await report_evidence(call, view, settings, redact=redact)
            for call, view in zip(calls, views, strict=True)
        }
        receipts = []
        for finding in findings:
            evidence = by_call[finding.call_id]
            receipts.extend(
                evidence[id]
                for id in (finding.claim_id, finding.verdict_id)
                if id is not None and id in evidence
            )
    gauntlet = (
        await WorkspaceScopedRepository(session, workspace_id, m.Gauntlet).get(run.gauntlet_id)
        if run.gauntlet_id
        else None
    )
    hecklers: dict[str, s.ReportHeckler] = {}
    for call in calls:
        if heckler_id := call.scenario_snapshot.get("heckler_id"):
            hecklers.setdefault(
                heckler_id,
                s.ReportHeckler(
                    id=heckler_id, name=call.scenario_snapshot.get("heckler_name", "Heckler")
                ),
            )
    report = s.ReportCard(
        id=row.id,
        run_id=run.id,
        visibility="public" if visible else "private",
        share_token=row.share_token if visible else None,
        share_url=f"/r/{row.share_token}" if visible else None,
        agent_name=run.agent_name,
        agent_version_label=run.agent_version_label,
        gauntlet_name=gauntlet.name if gauntlet else None,
        hecklers_used=list(hecklers.values()),
        pass_rate=run.pass_rate,
        findings_by_severity=dict(Counter(finding.severity for finding in findings)),
        claims=s.ClaimCounts(
            consistent=sum(call.claim_counts.consistent for call in run.calls),
            contradicted=sum(call.claim_counts.contradicted for call in run.calls),
            unverified=sum(call.claim_counts.unverified for call in run.calls),
        ),
        fixes_verified=run.fixes_verified_count,
        receipts=receipts,
        created_at=row.created_at,
    )
    if redact or any(call.purged_at is not None for call in calls):
        values = regex_values(
            [report.agent_name, report.agent_version_label, report.gauntlet_name or ""]
            + [heckler.name for heckler in report.hecklers_used]
        )
        report.agent_name = replace_values(report.agent_name, values)
        report.agent_version_label = replace_values(report.agent_version_label, values)
        if report.gauntlet_name:
            report.gauntlet_name = replace_values(report.gauntlet_name, values)
        for heckler in report.hecklers_used:
            heckler.name = replace_values(heckler.name, values)
    return report


@reports.post(
    "/runs/{id}/report-card",
    operation_id="createReportCard",
    dependencies=[Depends(permit("report"))],
    responses=errors(401, 503),
)
async def create_report_card(
    id: s.Id,
    body: s.ReportCardCreate,
    request: Request,
    session: Session,
    ctx: Context,
) -> s.ReportCard:
    await lock_workspace(session, ctx)
    run = await require(RunRepository(session, ctx.workspace_id), id)
    repo = WorkspaceScopedRepository(session, ctx.workspace_id, m.ReportCard)
    existing = await repo.page(None, 1, m.ReportCard.run_id == run.id)
    token = f"{ctx.workspace_id}.{secrets.token_urlsafe(32)}"
    if existing:
        row = existing[0]
        if row.visibility != body.visibility:
            updated = await repo.update(row.id, visibility=body.visibility, share_token=token)
            assert updated is not None
            row = updated
    else:
        row = await repo.add(run_id=id, visibility=body.visibility, share_token=token)
    return await report_view(session, row, settings=request.app.state.settings)


@reports.get("/r/{token}", operation_id="getPublicReportCard")
async def get_public_report_card(token: str, request: Request, session: Session) -> s.ReportCard:
    workspace_id, separator, secret = token.partition(".")
    if not separator or not workspace_id.startswith("wsp_") or len(secret) != 43:
        raise missing("Report card")
    try:
        TypeAdapter(s.Id).validate_python(workspace_id)
    except ValidationError as exc:
        raise missing("Report card") from exc
    repo = WorkspaceScopedRepository(session, workspace_id, m.ReportCard)
    rows = await repo.page(
        None, 1, m.ReportCard.share_token == token, m.ReportCard.visibility == "public"
    )
    if not rows:
        raise missing("Report card")
    return await report_view(session, rows[0], settings=request.app.state.settings)


@workspace_stats.get("/workspace/stats", operation_id="getWorkspaceStats")
async def get_workspace_stats(
    session: Session,
    ctx: Context,
    window: Annotated[Literal["7d"], Query(alias="range")] = "7d",
) -> s.WorkspaceStats:
    now = datetime.now(UTC)
    start = now - timedelta(days=int(window[:-1]))
    workspace_id = ctx.workspace_id
    runs = await session.scalar(
        select(func.count())
        .select_from(m.Run)
        .where(m.Run.workspace_id == workspace_id, m.Run.created_at.between(start, now))
    )
    call_filters = (m.Call.workspace_id == workspace_id, m.Call.created_at.between(start, now))
    calls = await session.scalar(select(func.count()).select_from(m.Call).where(*call_filters))
    has_contradiction = (
        select(m.Claim.id)
        .where(
            m.Claim.workspace_id == workspace_id,
            m.Claim.call_id == m.Call.id,
            m.Claim.outcome == m.ClaimOutcome.CONTRADICTED,
        )
        .exists()
    )
    candidates = await CallRepository(session, workspace_id).list(*call_filters, has_contradiction)
    fixes = await session.scalar(
        select(func.count())
        .select_from(m.Verification)
        .join(m.Call, m.Call.id == m.Verification.after_call_id)
        .where(
            m.Verification.workspace_id == workspace_id,
            m.Verification.outcome == m.VerificationResult.FIX_VERIFIED,
            m.Call.workspace_id == workspace_id,
            func.coalesce(m.Call.ended_at, m.Verification.created_at).between(start, now),
        )
    )
    evidence = await call_views(session, workspace_id, candidates)
    return s.WorkspaceStats(
        fixes_verified=fixes or 0,
        runs=runs or 0,
        calls=calls or 0,
        contradicted=sum(call.claim_counts.contradicted for call in evidence),
    )
