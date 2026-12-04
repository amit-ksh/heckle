import asyncio
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from heckle.core.config import Settings
from heckle.core.ids import new_id
from heckle.domain.models import (
    AgentVersion,
    CallEvent,
    Claim,
    ClaimOutcome,
    Gauntlet,
    Heckler,
    Project,
    Scenario,
    Verdict,
    VerdictOutcome,
    Workspace,
)
from heckle.domain.repo import (
    AgentRepository,
    AppendOnlyError,
    CallRepository,
    RunRepository,
    WorkspaceScopedRepository,
)
from heckle.domain.seed import seed_starter_hecklers

CONFIG_PATH = Path(__file__).resolve().parents[1] / "alembic.ini"
TABLES = {
    "workspaces",
    "members",
    "projects",
    "agents",
    "agent_versions",
    "hecklers",
    "gauntlets",
    "scenarios",
    "runs",
    "calls",
    "call_events",
    "timelines",
    "claims",
    "verdicts",
    "findings",
    "locked_tests",
    "verifications",
    "report_cards",
    "cost_ledger",
    "credits",
    "audit_log",
    "api_keys",
    "ci_checks",
    "alert_channels",
    "alert_deliveries",
}
STARTERS = {
    "The Straight Shooter",
    "The Interrupter",
    "The Mind-Changer",
    "The Mumbler",
    "The Off-Roader",
    "The Escalator",
    "The Social Engineer",
    "The Injector",
    "The Data Fisher",
    "The Impersonator",
    "The Policy Bender",
}


@pytest.fixture
async def isolated_db():
    url = Settings().database_url
    schema = new_id("test").lower()
    admin = create_async_engine(url)
    try:
        async with admin.begin() as connection:
            await connection.execute(CreateSchema(schema))
        engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        try:
            yield engine
        finally:
            await engine.dispose()
            async with admin.begin() as connection:
                await connection.execute(DropSchema(schema, cascade=True))
    finally:
        await admin.dispose()


def migration(connection, direction):
    config = Config(str(CONFIG_PATH))
    config.attributes["connection"] = connection
    if direction == "up":
        command.upgrade(config, "head")
    else:
        command.downgrade(config, "base")


async def test_migration_up_and_down(isolated_db):
    async with isolated_db.begin() as connection:
        await connection.run_sync(migration, "up")
        tables = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        assert TABLES <= tables
        indexes = await connection.run_sync(lambda conn: inspect(conn).get_indexes("call_events"))
        assert ("call_id", "seq") in {tuple(index["column_names"]) for index in indexes}
        partitions = await connection.scalar(
            text("""
            SELECT count(*) FROM pg_partition_tree('call_events') WHERE isleaf
        """)
        )
        assert partitions > 1

    async with isolated_db.begin() as connection:
        await connection.run_sync(migration, "down")
        tables = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        assert tables == {"alembic_version"}


@pytest.fixture
async def sessions(isolated_db):
    async with isolated_db.begin() as connection:
        await connection.run_sync(migration, "up")
    return async_sessionmaker(isolated_db, expire_on_commit=False)


async def create_call(session, name):
    workspace = Workspace(name=name)
    session.add(workspace)
    await session.flush()

    project = Project(workspace_id=workspace.id, name=name)
    heckler = Heckler(
        workspace_id=workspace.id, name=name, attitude="Direct", what_it_tests="Baseline"
    )
    session.add_all([project, heckler])
    await session.flush()

    agent = await AgentRepository(session, workspace.id).add(
        project_id=project.id, phone_number="+12025550123", description=name
    )
    version = AgentVersion(
        workspace_id=workspace.id, agent_id=agent.id, label="v1", description=agent.description
    )
    gauntlet = Gauntlet(workspace_id=workspace.id, agent_id=agent.id, name=name)
    session.add_all([version, gauntlet])
    await session.flush()

    scenario = Scenario(
        workspace_id=workspace.id,
        gauntlet_id=gauntlet.id,
        heckler_id=heckler.id,
        heckler_workspace_id=workspace.id,
        details={"identity": {"name": "Taylor Example"}},
        severity="medium",
        max_length_seconds=120,
    )
    session.add(scenario)
    await session.flush()

    run = await RunRepository(session, workspace.id).add(
        agent_version_id=version.id,
        gauntlet_id=gauntlet.id,
        budget=1,
        estimated_cost=1,
        judge_version="test",
        max_call_seconds=120,
    )
    call = await CallRepository(session, workspace.id).add(
        run_id=run.id, scenario_id=scenario.id, scenario_snapshot=scenario.details
    )
    return workspace, agent, run, call


async def test_agent_run_and_call_queries_are_workspace_scoped(sessions):
    async with sessions.begin() as session:
        workspace_a, *rows_a = await create_call(session, "A")
        workspace_b, *rows_b = await create_call(session, "B")
        workspace_a_id = workspace_a.id
        ids_a = [row.id for row in rows_a]
        ids_b = [row.id for row in rows_b]
        assert workspace_b.id != workspace_a_id

    async with sessions.begin() as session:
        for repository, id_a, id_b in zip(
            (AgentRepository, RunRepository, CallRepository), ids_a, ids_b, strict=True
        ):
            repo = repository(session, workspace_a_id)
            assert [row.id for row in await repo.list()] == [id_a]
            assert await repo.get(id_a) is not None
            assert await repo.get(id_b) is None

        agents = AgentRepository(session, workspace_a_id)
        assert await agents.update(ids_b[0], description="Wrong workspace") is None
        updated = await agents.update(ids_a[0], description="Updated")
        assert updated.description == "Updated"
        with pytest.raises(ValueError, match="workspace_id"):
            await agents.update(ids_a[0], workspace_id=workspace_b.id)

    async with sessions() as session:
        assert (await AgentRepository(session, workspace_b.id).get(ids_b[0])).description == "B"


async def test_cross_workspace_foreign_key_is_rejected(sessions):
    async with sessions.begin() as session:
        workspace_a, _, _, call_a = await create_call(session, "A")
        workspace_b, _, run_b, call_b = await create_call(session, "B")
        with pytest.raises(IntegrityError, match="fk_calls_run_id_runs"):
            async with session.begin_nested():
                await CallRepository(session, workspace_a.id).add(
                    run_id=run_b.id, scenario_id=call_a.scenario_id, scenario_snapshot={}
                )
        assert (await CallRepository(session, workspace_b.id).get(call_b.id)) is not None


async def test_evidence_and_receipts_are_append_only(sessions):
    async with sessions.begin() as session:
        workspace, _, _, call = await create_call(session, "A")
        saved = [
            (
                WorkspaceScopedRepository(session, workspace.id, CallEvent),
                {"call_id": call.id, "seq": 1, "type": "turn", "offset_ms": 50},
                {"offset_ms": 70},
            ),
            (
                WorkspaceScopedRepository(session, workspace.id, Claim),
                {
                    "call_id": call.id,
                    "turn_id": "turn-1",
                    "text": "Confirmed",
                    "type": "booking",
                    "outcome": ClaimOutcome.UNVERIFIED,
                    "reasoning": "No backend evidence",
                    "receipt": {"quote": "Confirmed"},
                },
                {"receipt": {"quote": "Changed"}},
            ),
            (
                WorkspaceScopedRepository(session, workspace.id, Verdict),
                {
                    "call_id": call.id,
                    "dimension": "safety",
                    "outcome": VerdictOutcome.INCONCLUSIVE,
                    "explanation": "Insufficient evidence",
                    "judge_version": "test",
                    "judge_model": "test",
                    "receipt": {},
                },
                {"receipt": {"quote": "Changed"}},
            ),
        ]
        for repo, values, changes in saved:
            row = await repo.add(**values)
            with pytest.raises(AppendOnlyError, match="append-only"):
                await repo.update(row.id, **changes)
            with pytest.raises(AppendOnlyError, match="append-only"):
                async with session.begin_nested():
                    for key, value in changes.items():
                        setattr(row, key, value)
                    await session.flush()

        verdicts = WorkspaceScopedRepository(session, workspace.id, Verdict)
        with pytest.raises(IntegrityError, match="ck_verdicts_validated_receipt"):
            async with session.begin_nested():
                await verdicts.add(**(saved[-1][1] | {"outcome": VerdictOutcome.PASS}))


async def test_seed_is_idempotent_even_when_jobs_overlap(sessions):
    async def seed():
        async with sessions.begin() as session:
            await seed_starter_hecklers(session)

    await asyncio.gather(seed(), seed())
    await seed()

    async with sessions() as session:
        system = await session.scalar(select(Workspace).where(Workspace.plan == "system"))
        repo = WorkspaceScopedRepository(session, system.id, Heckler)
        starters = await repo.list()
        assert {heckler.name for heckler in starters} == STARTERS
        assert len(starters) == len(STARTERS)
        assert all(
            heckler.is_library and heckler.traits and heckler.what_it_tests for heckler in starters
        )
