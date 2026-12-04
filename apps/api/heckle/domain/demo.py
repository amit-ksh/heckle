"""Load the synthetic design canvas into an explicitly selected workspace."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from secrets import token_urlsafe

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import fixtures as demo
from heckle.api.gauntlets import heckler_fields, save_scenario
from heckle.domain import models as m
from heckle.domain.repo import RunRepository, WorkspaceScopedRepository
from heckle.domain.seed import seed_starter_hecklers
from heckle.workers.generation import fallback


async def seed_demo(session: AsyncSession, workspace_id: str) -> None:
    workspace = await session.get(m.Workspace, workspace_id, with_for_update=True)
    if workspace is None or workspace_id == m.LIBRARY_WORKSPACE_ID:
        raise ValueError("Select an existing, non-library workspace")

    def key(id: str) -> str:
        prefix, _, _ = id.partition("_")
        return f"{prefix}_{sha256(f'{workspace_id}:{id}'.encode()).hexdigest()[:26].upper()}"

    await seed_starter_hecklers(session)
    agent = demo.AGENT
    agents = WorkspaceScopedRepository(session, workspace_id, m.Agent)
    calls = WorkspaceScopedRepository(session, workspace_id, m.Call)
    if await agents.get(key(agent.id)) is not None:
        for call in demo.CALLS.values():
            row = await calls.get(key(call.id))
            if row is not None:
                await seed_demo_cost(session, row, key(f"cst_{call.id}"))
        await seed_custom_examples(
            session,
            workspace_id,
            key(agent.id),
            key(demo.CUSTOM_HECKLER_ID),
            key(demo.SECURITY_GAUNTLET_ID),
        )
        return
    offset = datetime.now(UTC) - timedelta(minutes=10) - demo.STAMP
    project = await WorkspaceScopedRepository(session, workspace_id, m.Project).add(
        name="Demo clinic"
    )
    await agents.add(
        id=key(agent.id),
        project_id=project.id,
        name=agent.name,
        phone_number=agent.phone_number,
        description=agent.description,
        language=agent.language,
        prompt=agent.prompt,
        simulated_agent_bug=agent.simulated_agent_bug,
        simulated_security_bug=agent.simulated_security_bug,
        created_at=agent.created_at + offset,
        updated_at=agent.updated_at + offset,
    )
    versions = WorkspaceScopedRepository(session, workspace_id, m.AgentVersion)
    before_version = await versions.add(
        agent_id=key(agent.id),
        label="v2",
        description=agent.description,
        created_at=demo.STAMP + offset - timedelta(days=1),
    )
    await versions.add(
        **(
            demo.VERSION.model_dump()
            | {
                "id": key(demo.VERSION.id),
                "agent_id": key(agent.id),
                "created_at": demo.VERSION.created_at + offset,
            }
        )
    )
    await WorkspaceScopedRepository(session, workspace_id, m.Gauntlet).add(
        **(
            demo.GAUNTLET.model_dump(exclude={"scenarios", "generation_status"})
            | {
                "id": key(demo.GAUNTLET.id),
                "agent_id": key(agent.id),
                "created_at": demo.GAUNTLET.created_at + offset,
            }
        )
    )
    for scenario in demo.GAUNTLET.scenarios:
        await WorkspaceScopedRepository(session, workspace_id, m.Scenario).add(
            id=key(scenario.id),
            gauntlet_id=key(demo.GAUNTLET.id),
            heckler_id=scenario.heckler_id,
            heckler_workspace_id=m.LIBRARY_WORKSPACE_ID,
            severity=scenario.severity,
            max_length_seconds=scenario.max_call_duration_ms // 1000,
            details=scenario.model_dump(mode="json"),
        )
    run = demo.RUN
    runs = RunRepository(session, workspace_id)
    shared_run_fields = dict(
        budget=Decimal(run.budget_cents) / 100,
        estimated_cost=Decimal(run.estimated_cost_cents) / 100,
        judge_version=run.judge_version,
        max_call_seconds=run.max_call_duration_ms // 1000,
    )
    await runs.add(
        id=key(demo.VERIFICATION.before.run_id),
        agent_version_id=before_version.id,
        scenario_id=key(demo.SCENARIOS[0].id),
        status="done",
        created_at=run.created_at + offset - timedelta(days=1),
        actual_cost=Decimal(demo.CALLS[demo.VERIFICATION.before.call_id].actual_cost_cents or 0)
        / 100,
        **shared_run_fields,
    )
    await runs.add(
        id=key(run.id),
        agent_version_id=key(run.agent_version_id),
        gauntlet_id=key(demo.GAUNTLET.id),
        status="done",
        created_at=run.created_at + offset,
        actual_cost=Decimal(run.actual_cost_cents) / 100,
        **shared_run_fields,
    )
    assert demo.VERIFICATION.after is not None
    after_run = demo.VERIFICATION.after.run_id
    await runs.add(
        id=key(after_run),
        agent_version_id=key(run.agent_version_id),
        scenario_id=key(demo.SCENARIOS[0].id),
        status="done",
        created_at=demo.VERIFICATION.created_at + offset,
        actual_cost=Decimal(demo.CALLS[demo.VERIFICATION.after.call_id].actual_cost_cents or 0)
        / 100,
        **shared_run_fields,
    )
    scenarios = {row.id: row for row in demo.GAUNTLET.scenarios}
    run_dates = {
        run.id: run.created_at,
        demo.VERIFICATION.before.run_id: run.created_at - timedelta(days=1),
        after_run: demo.VERIFICATION.created_at,
    }
    for call in demo.CALLS.values():
        scenario = scenarios[call.scenario_id]
        snapshot = scenario.model_dump(mode="json") | {
            "id": key(scenario.id),
            "gauntlet_id": key(demo.GAUNTLET.id),
            "heckler_name": call.heckler_name,
        }
        row = await calls.add(
            id=key(call.id),
            run_id=key(call.run_id),
            scenario_id=key(call.scenario_id),
            scenario_snapshot=snapshot,
            status=m.CallStatus.DONE if call.status == m.CallStatus.JUDGING else call.status,
            started_at=call.started_at + offset if call.started_at else None,
            ended_at=call.ended_at + offset if call.ended_at else None,
            created_at=run_dates[call.run_id] + offset,
            actual_cost=Decimal(call.actual_cost_cents or 0) / 100,
        )
        await seed_demo_cost(session, row, key(f"cst_{call.id}"))
        await WorkspaceScopedRepository(session, workspace_id, m.Timeline).add(
            call_id=key(call.id),
            turns=[turn.model_dump(mode="json") for turn in call.turns],
            metrics=call.metrics.model_dump(mode="json") | {"summary": call.summary},
            truth_ledger=[item.model_dump(mode="json") for item in call.truth_ledger],
        )
        for claim in call.claims:
            fields = claim.model_dump(exclude={"severity", "offset_ms"})
            fields["id"] = key(f"{fields['id']}:{call.id}")
            await WorkspaceScopedRepository(session, workspace_id, m.Claim).add(
                call_id=key(call.id),
                **fields,
            )
        for verdict in call.verdicts:
            fields = verdict.model_dump()
            fields["id"] = key(f"{fields['id']}:{call.id}")
            await WorkspaceScopedRepository(session, workspace_id, m.Verdict).add(
                call_id=key(call.id),
                validated=bool(verdict.receipt and verdict.receipt.validated),
                **fields,
            )
    finding = demo.FINDING
    await WorkspaceScopedRepository(session, workspace_id, m.Finding).add(
        id=key(finding.id),
        call_id=key(finding.call_id),
        claim_id=key(f"{demo.CLAIMS[0].id}:{finding.call_id}"),
        category=finding.category,
        dimensions=finding.dimensions,
        severity=finding.severity,
        status=finding.status,
        likely_cause=finding.likely_cause,
        created_at=finding.created_at + offset,
    )
    locked = demo.LOCKED_TEST
    await WorkspaceScopedRepository(session, workspace_id, m.LockedTest).add(
        id=key(locked.id),
        source_finding_id=key(locked.source_finding_id),
        frozen_scenario=locked.scenario.model_dump(mode="json")
        | {
            "id": key(locked.scenario.id),
            "gauntlet_id": key(demo.GAUNTLET.id),
        },
        frozen_heckler={"name": locked.heckler_name},
        frozen_identity=locked.identity.model_dump(mode="json"),
        failing_moment=locked.failing_moment.model_dump(mode="json"),
        created_at=locked.created_at + offset,
    )
    verification = demo.VERIFICATION
    assert verification.after is not None
    await WorkspaceScopedRepository(session, workspace_id, m.Verification).add(
        id=key(verification.id),
        locked_test_id=key(locked.id),
        before_call_id=key(verification.before.call_id),
        after_call_id=key(verification.after.call_id),
        outcome=verification.outcome,
        created_at=verification.created_at + offset,
    )
    await WorkspaceScopedRepository(session, workspace_id, m.ReportCard).add(
        id=key(demo.REPORT.id),
        run_id=key(run.id),
        visibility="public",
        share_token=f"{workspace_id}.{token_urlsafe(32)}",
        created_at=demo.STAMP + offset,
    )

    await seed_custom_examples(
        session,
        workspace_id,
        key(agent.id),
        key(demo.CUSTOM_HECKLER_ID),
        key(demo.SECURITY_GAUNTLET_ID),
    )


async def seed_demo_cost(session: AsyncSession, call: m.Call, cost_id: str) -> None:
    await session.execute(
        insert(m.CostLedger)
        .values(
            id=cost_id,
            workspace_id=call.workspace_id,
            call_id=call.id,
            created_at=call.ended_at or call.created_at,
            twilio_minutes=0,
            twilio_cost=0,
            llm_tokens=0,
            llm_cost=call.actual_cost,
            breakdown={"source": "demo"},
        )
        .on_conflict_do_nothing(index_elements=[m.CostLedger.id])
    )


async def seed_custom_examples(
    session: AsyncSession,
    workspace_id: str,
    agent_id: str,
    heckler_id: str,
    gauntlet_id: str,
) -> None:
    hecklers = WorkspaceScopedRepository(session, workspace_id, m.Heckler)
    if await hecklers.get(heckler_id) is None:
        fields = await heckler_fields(
            session,
            workspace_id,
            demo.CUSTOM_HECKLER.model_dump(mode="json", exclude_unset=True),
        )
        await hecklers.add(id=heckler_id, **fields)
    gauntlets = WorkspaceScopedRepository(session, workspace_id, m.Gauntlet)
    if await gauntlets.get(gauntlet_id) is None:
        await gauntlets.add(id=gauntlet_id, agent_id=agent_id, name="Security basics")
        for scenario in fallback(5, "security").scenarios:
            await save_scenario(session, workspace_id, scenario, gauntlet_id=gauntlet_id)
