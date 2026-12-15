"""Set a workspace's plan without a billing provider.

Usage: uv run python -m heckle.tools.set_plan --workspace wsp_... --plan team
"""

import argparse
import asyncio
from time import time
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.api.auth import plan_features
from heckle.core.config import Settings
from heckle.core.database import database_engine
from heckle.domain.credits import Plan
from heckle.domain.models import AuditLog, Workspace


async def set_plan(session: AsyncSession, workspace_id: str, plan: Plan) -> None:
    workspace = await session.scalar(
        select(Workspace).where(Workspace.id == workspace_id).with_for_update()
    )
    if workspace is None:
        raise LookupError(f"Workspace {workspace_id} not found")
    previous = workspace.plan
    workspace.plan = plan
    workspace.billing_features = sorted(plan_features(plan))
    workspace.billing_observed_at = int(time() * 1000)
    workspace.billing_expires_at = None
    workspace.billing_source = "operator"
    session.add(
        AuditLog(
            workspace_id=workspace_id,
            actor="operator",
            action="workspace.plan_set",
            target=workspace_id,
            details={"previous_plan": previous, "plan": plan},
        )
    )


async def run(workspace_id: str, plan: Plan) -> None:
    engine = database_engine(Settings().database_url)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False).begin() as session:
            await set_plan(session, workspace_id, plan)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--plan", required=True, choices=("free", "pro", "team"))
    args = parser.parse_args(argv)
    try:
        asyncio.run(run(args.workspace, cast(Plan, args.plan)))
    except LookupError as exc:
        raise SystemExit(str(exc)) from exc
    print(f"{args.workspace} is now on the {args.plan} plan")


if __name__ == "__main__":
    main()
