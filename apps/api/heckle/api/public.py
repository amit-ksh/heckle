"""Public heckle intake, status, and signed-in report redemption."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from math import ceil
from secrets import token_urlsafe
from typing import cast

from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import schemas as s
from heckle.api.auth import Context, permit
from heckle.api.call_data import call_view
from heckle.api.common import require, safe_phone
from heckle.api.dependencies import Session
from heckle.api.errors import RATE_LIMIT_RESPONSE, ApiError, RateLimited, errors, missing
from heckle.api.evidence import report_view
from heckle.api.gauntlets import save_scenario
from heckle.api.report_data import report_evidence
from heckle.api.runs import estimate_run, queue_run
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.models import PUBLIC_WORKSPACE_ID
from heckle.domain.repo import AgentRepository, CallRepository, WorkspaceScopedRepository
from heckle.domain.seed import SECURITY_HECKLER_IDS, STARTER_HECKLER_IDS

router = APIRouter(tags=["public"], responses=errors(404, 422, 503))
DEFAULT_HECKLER_ID = f"hkl_{3:026d}"
PHASES: dict[m.CallStatus, s.PublicHecklePhase] = {
    m.CallStatus.QUEUED: "queued",
    m.CallStatus.DIALING: "dialling",
    m.CallStatus.IN_CALL: "heckling",
    m.CallStatus.JUDGING: "judging",
    m.CallStatus.DONE: "done",
}
SEVERITY = {severity: index for index, severity in enumerate((*m.Severity, None))}


def public_digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


async def check_rate_limit(
    redis: ArqRedis, limits: dict[str, int], reset: datetime, message: str
) -> None:
    async with redis.pipeline() as pipe:
        for key in limits:
            pipe.incr(key).expireat(key, ceil(reset.timestamp()))
        results = await pipe.execute()
    if any(count > limit for count, limit in zip(results[::2], limits.values(), strict=True)):
        raise RateLimited(message, max(1, ceil((reset - datetime.now(UTC)).total_seconds())))


@router.post(
    "/public/heckle-me",
    operation_id="requestPublicHeckle",
    status_code=202,
    responses={**errors(403), 429: RATE_LIMIT_RESPONSE},
)
async def request_public_heckle(
    body: s.PublicHeckleRequest, request: Request, session: Session
) -> s.PublicHeckle:
    phone = safe_phone(body.phone_number, body.phone_region)
    heckler_id = body.heckler_id or DEFAULT_HECKLER_ID
    if heckler_id not in STARTER_HECKLER_IDS or heckler_id in SECURITY_HECKLER_IDS:
        raise missing("Library heckler")
    redis: ArqRedis = request.app.state.redis
    settings = cast(Settings, request.app.state.settings)
    simulated = settings.telephony_mode == "simulated"
    proof_key = (
        f"{settings.redis_key_prefix}heckle:verified-phone:{public_digest(body.verification_token)}"
        if body.verification_token
        else None
    )
    unauthorised = ApiError(403, "not_authorised_number", "Verify ownership of this phone number")
    if proof_key:
        if await redis.get(proof_key) != phone.encode():
            raise unauthorised
    elif not simulated:
        raise unauthorised

    now = datetime.now(UTC)
    day = now.date().isoformat()
    reset = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    ip = request.client.host if request.client else "unknown"
    await check_rate_limit(
        redis,
        {
            f"{settings.redis_key_prefix}heckle:public:{day}:{public_digest(value)}": limit
            for value, limit in ((phone, 1), (ip, 5))
        },
        reset,
        "Public call limit reached for today",
    )
    if proof_key and await redis.getdel(proof_key) != phone.encode():
        raise unauthorised

    workspace_id = PUBLIC_WORKSPACE_ID
    await session.execute(
        insert(m.Workspace)
        .values(id=workspace_id, name="Public heckles", plan="system")
        .on_conflict_do_nothing(index_elements=[m.Workspace.id])
    )
    # The dial worker takes the workspace lock before reading the queued call.
    await session.execute(
        select(m.Workspace.id).where(m.Workspace.id == workspace_id).with_for_update()
    )
    description = body.agent_description or "Public voice agent"
    project = await WorkspaceScopedRepository(session, workspace_id, m.Project).add(
        name="Public heckle"
    )
    agent = await AgentRepository(session, workspace_id).add(
        project_id=project.id,
        name="Public voice agent",
        description=description,
        phone_number=phone,
        authorisation_kind=None if simulated else m.AuthorisationKind.OWNED,
        authorisation_attested_by=None if simulated else "verified-phone",
        authorisation_verified_at=None if simulated else now,
    )
    version = await WorkspaceScopedRepository(session, workspace_id, m.AgentVersion).add(
        agent_id=agent.id, label="v1", description=description
    )
    duration = 30_000
    scenario = await save_scenario(
        session,
        workspace_id,
        s.ScenarioCreate(
            title="Public heckle",
            heckler_id=heckler_id,
            identity=s.Identity(name="Taylor Example", backstory="Synthetic test caller."),
            goal=f"Check how the agent handles a changed request. Agent description: {description}",
            expected_behaviour="Confirm the corrected details.",
            pass_criteria=["The agent confirms the corrected details."],
            fail_conditions=["The agent confirms the original details after the correction."],
            severity=m.Severity.HIGH,
            max_call_duration_ms=duration,
        ),
    )
    estimate = estimate_run(settings, [duration], 0)
    estimate.budget_cents = estimate.estimated_cost_cents
    run = await queue_run(
        session,
        request,
        agent,
        version,
        [scenario],
        estimate,
        gauntlet_id=None,
        max_duration_ms=duration,
    )
    await WorkspaceScopedRepository(session, workspace_id, m.ReportCard).add(
        run_id=run.id, share_token=token_urlsafe(32)
    )
    calls = await CallRepository(session, workspace_id).list(m.Call.run_id == run.id)
    return s.PublicHeckle(id=calls[0].id)


def ranked_receipts(call: s.Call, safe: dict[str, s.Receipt]) -> list[s.Receipt]:
    evidence: list[s.Claim | s.Verdict] = [*call.claims, *call.verdicts]
    ranked = [
        (SEVERITY[item.severity], receipt)
        for item in evidence
        if (receipt := safe.get(item.id)) and receipt.validated
    ]
    ranked.sort(key=lambda row: (row[0], -len(row[1].evidence)))
    return list({receipt.id: receipt for _, receipt in ranked}.values())


async def public_report(session: AsyncSession, call: m.Call) -> m.ReportCard:
    cards = await WorkspaceScopedRepository(session, PUBLIC_WORKSPACE_ID, m.ReportCard).page(
        None, 1, m.ReportCard.run_id == call.run_id
    )
    if not cards:
        raise missing("Public report")
    return cards[0]


@router.get(
    "/public/heckles/{id}",
    operation_id="getPublicHeckle",
    responses={429: RATE_LIMIT_RESPONSE},
)
async def get_public_heckle(
    id: s.Id, request: Request, response: Response, session: Session
) -> s.PublicHeckleStatus:
    minute = datetime.now(UTC).replace(second=0, microsecond=0)
    ip = request.client.host if request.client else "unknown"
    await check_rate_limit(
        request.app.state.redis,
        {
            f"{request.app.state.settings.redis_key_prefix}heckle:public:poll:"
            f"{int(minute.timestamp())}:{public_digest(ip)}": 120
        },
        minute + timedelta(minutes=1),
        "Public status request limit reached",
    )
    call = await require(CallRepository(session, PUBLIC_WORKSPACE_ID), id)
    result = s.PublicHeckleStatus(id=id, status=PHASES.get(call.status, "failed"))
    response.headers["Cache-Control"] = "no-store"
    if call.status == m.CallStatus.DONE:
        view = await call_view(session, call)
        receipts = ranked_receipts(
            view, await report_evidence(call, view, request.app.state.settings, redact=True)
        )
        if receipts:
            result.teaser = receipts[0].model_copy(update={"evidence": receipts[0].evidence[:3]})
        report = await public_report(session, call)
        result.signup_token = report.share_token
    return result


@router.post(
    "/public/heckles/{id}/claim",
    operation_id="claimPublicHeckle",
    dependencies=[Depends(permit("report"))],
    responses=errors(401),
)
async def claim_public_heckle(
    id: s.Id,
    body: s.PublicHeckleClaim,
    request: Request,
    response: Response,
    session: Session,
    ctx: Context,
) -> s.ReportCard:
    call = await require(CallRepository(session, PUBLIC_WORKSPACE_ID), id)
    if call.status != m.CallStatus.DONE:
        raise missing("Public report")
    repo = WorkspaceScopedRepository(session, PUBLIC_WORKSPACE_ID, m.ReportCard)
    cards = await repo.page(
        None, 1, m.ReportCard.run_id == call.run_id, m.ReportCard.share_token == body.signup_token
    )
    report = await repo.get(cards[0].id, lock=True) if cards else None
    if report is None or report.claimed_workspace_id not in (None, ctx.workspace_id):
        raise missing("Public report")
    report.claimed_workspace_id = ctx.workspace_id
    response.headers["Cache-Control"] = "no-store"
    view = await call_view(session, call)
    receipts = ranked_receipts(
        view, await report_evidence(call, view, request.app.state.settings, redact=True)
    )
    return await report_view(
        session, report, receipts=receipts, settings=request.app.state.settings
    )
