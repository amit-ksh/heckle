"""Credit grants and per-call debits from the measured cost ledger."""

from datetime import UTC, date, datetime, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.domain import models as m

type Plan = Literal["free", "pro", "team"]
ALLOWANCES: dict[Plan, int] = {"free": 30, "pro": 300, "team": 1000}


def calendar_month(at: datetime) -> tuple[datetime, datetime]:
    start = at.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start, (start + timedelta(days=32)).replace(day=1)


async def grant_credits(
    session: AsyncSession,
    workspace_id: str,
    plan: Plan,
    starts_at: datetime,
    reset_at: datetime,
    *,
    event_at: int = 0,
) -> m.CreditGrant:
    stmt = insert(m.CreditGrant).values(
        workspace_id=workspace_id,
        plan=plan,
        starts_at=starts_at,
        reset_at=reset_at,
        amount=ALLOWANCES[plan],
        clerk_event_at=event_at,
    )
    # Delivery IDs can differ for the same renewal. The period identifies the grant.
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=[
                m.CreditGrant.workspace_id,
                m.CreditGrant.plan,
                m.CreditGrant.starts_at,
            ],
            set_={
                "reset_at": stmt.excluded.reset_at,
                "clerk_event_at": stmt.excluded.clerk_event_at,
            },
            where=m.CreditGrant.clerk_event_at < event_at,
        )
    )
    grant = await session.get(
        m.CreditGrant, (workspace_id, plan, starts_at), populate_existing=True
    )
    assert grant is not None
    return grant


async def current_grant(session: AsyncSession, workspace_id: str, plan: Plan) -> m.CreditGrant:
    now = datetime.now(UTC)
    grant = await session.scalar(
        select(m.CreditGrant)
        .where(
            m.CreditGrant.workspace_id == workspace_id,
            m.CreditGrant.plan == plan,
            m.CreditGrant.starts_at <= now,
            m.CreditGrant.reset_at > now,
        )
        .order_by((m.CreditGrant.clerk_event_at > 0).desc(), m.CreditGrant.starts_at.desc())
        .limit(1)
    )
    if grant is not None:
        return grant
    return await grant_credits(session, workspace_id, plan, *calendar_month(now))


async def usage(session: AsyncSession, grant: m.CreditGrant) -> tuple[int, list[tuple[date, int]]]:
    # Call cost rows can also contain LLM usage from simulations and standalone previews.
    # Aggregate by call before rounding so multiple cost entries never round the same call twice.
    ledger = m.CostLedger
    at = func.coalesce(m.Call.ended_at, ledger.created_at)
    debits = (
        select(
            func.date(func.timezone("UTC", at)).label("day"),
            func.ceil(
                func.greatest(
                    func.sum(ledger.twilio_minutes).filter(
                        m.Call.ended_at.is_not(None), m.Call.status != m.CallStatus.VOICEMAIL
                    ),
                    0,
                )
            ).label("credits"),
            func.sum(ledger.twilio_cost + ledger.llm_cost).label("cost"),
        )
        .outerjoin(
            m.Call, (m.Call.id == ledger.call_id) & (m.Call.workspace_id == ledger.workspace_id)
        )
        .where(
            ledger.workspace_id == grant.workspace_id,
            at >= grant.starts_at,
            at < grant.reset_at,
        )
        .group_by("day", ledger.call_id)
        .subquery()
    )
    per_day = (
        await session.execute(
            select(debits.c.day, func.sum(debits.c.credits), func.sum(debits.c.cost))
            .group_by(debits.c.day)
            .order_by(debits.c.day)
        )
    ).all()
    return (
        sum(int(credits) for _, credits, _ in per_day),
        [(day, round(cost * 100)) for day, _, cost in per_day],
    )
