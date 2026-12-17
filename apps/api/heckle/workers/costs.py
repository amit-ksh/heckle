"""Track measured call cost and reserve budget before a provider dial."""

from dataclasses import asdict
from decimal import Decimal
from math import ceil
from typing import Literal

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.repo import RunRepository, WorkspaceScopedRepository
from heckle.gateway.events import Event
from heckle.llm.usage import TokenUsage

log = structlog.get_logger(__name__)
IN_FLIGHT = (m.CallStatus.DIALING, m.CallStatus.IN_CALL, m.CallStatus.JUDGING)
USD_PRECISION = Decimal("0.00000001")


async def reserve_cost(
    session: AsyncSession, run: m.Run, call: m.Call, settings: Settings, duration_seconds: int
) -> bool:
    """The caller holds the run row lock until the dial reservation commits."""
    reserved = await session.scalar(
        select(func.sum(func.greatest(m.Call.reserved_cost - m.Call.actual_cost, 0))).where(
            m.Call.workspace_id == call.workspace_id,
            m.Call.run_id == call.run_id,
            m.Call.status.in_(IN_FLIGHT),
        )
    )
    estimate = (Decimal(duration_seconds) * settings.estimated_cents_per_minute / 6000).quantize(
        USD_PRECISION
    )
    if settings.telephony_mode == "twilio" and call.scenario_snapshot.get("channel") != "chat":
        minutes = (duration_seconds + 59) // 60
        estimate = max(estimate, Decimal(minutes * settings.telephony_price_per_minute_cents) / 100)
    if run.actual_cost + (reserved or 0) + estimate > run.budget:
        return False
    call.reserved_cost = estimate
    return True


def _token_cost(settings: Settings, tier: Literal["fast", "smart"], usage: TokenUsage) -> Decimal:
    price = settings.llm_prices_per_million.get(tier)
    if price is None:
        if usage.input_tokens or usage.output_tokens:
            log.warning("llm_price_unconfigured", tier=tier, provider=settings.llm_provider)
        return Decimal(0)
    return (usage.input_tokens * price.input + usage.output_tokens * price.output) / 1_000_000


async def record_costs(
    session: AsyncSession,
    call: m.Call,
    settings: Settings,
    *,
    fast_total: TokenUsage | None = None,
    smart_attempt: TokenUsage | None = None,
    twilio_seconds: Decimal | None = None,
) -> None:
    """Under the call lock, replace measured fast totals and add newly incurred smart usage."""
    repo = WorkspaceScopedRepository(session, call.workspace_id, m.CostLedger)
    rows = await repo.page(
        None,
        1,
        m.CostLedger.call_id == call.id,
        m.CostLedger.breakdown["source"].as_string() == "call_meter",
    )
    row = rows[0] if rows else None
    breakdown = row.breakdown if row else {}
    fast = TokenUsage(**breakdown.get("fast", {}))
    smart = TokenUsage(**breakdown.get("smart", {}))
    llm_cost = row.llm_cost if row else Decimal(0)
    twilio_cost = row.twilio_cost if row else Decimal(0)
    twilio_minutes = row.twilio_minutes if row else Decimal(0)
    if fast_total is not None:
        delta = TokenUsage(
            max(0, fast_total.input_tokens - fast.input_tokens),
            max(0, fast_total.output_tokens - fast.output_tokens),
        )
        llm_cost += _token_cost(settings, "fast", delta)
        fast.add(delta)
    if smart_attempt is not None:
        llm_cost += _token_cost(settings, "smart", smart_attempt)
        smart.add(smart_attempt)
    if twilio_seconds is not None:
        twilio_minutes = twilio_seconds / 60
        twilio_cost = (
            Decimal(ceil(twilio_minutes) * settings.telephony_price_per_minute_cents) / 100
        )
    llm_cost = llm_cost.quantize(USD_PRECISION)
    twilio_cost = twilio_cost.quantize(USD_PRECISION)
    fields = {
        "twilio_minutes": twilio_minutes.quantize(USD_PRECISION),
        "twilio_cost": twilio_cost,
        "llm_tokens": fast.input_tokens
        + fast.output_tokens
        + smart.input_tokens
        + smart.output_tokens,
        "llm_cost": llm_cost,
        "breakdown": {"source": "call_meter", "fast": asdict(fast), "smart": asdict(smart)},
    }
    previous = row.llm_cost + row.twilio_cost if row else Decimal(0)
    delta_cost = llm_cost + twilio_cost - previous
    if delta_cost:
        run = await RunRepository(session, call.workspace_id).get(call.run_id, lock=True)
        assert run is not None
        call.actual_cost += delta_cost
        run.actual_cost += delta_cost
    if row is None:
        await repo.add(call_id=call.id, **fields)
    else:
        for key, value in fields.items():
            setattr(row, key, value)


async def record_preview_cost(
    session: AsyncSession,
    workspace_id: str,
    settings: Settings,
    preview_id: str,
    heckler_id: str,
    events: list[Event],
) -> None:
    usage, estimated = TokenUsage(), TokenUsage()
    for event in events:
        if event.type == "llm_usage" and event.data["tier"] == "fast":
            usage.add(TokenUsage(event.data["input_tokens"], event.data["output_tokens"]))
        if event.type == "llm_usage_estimate":
            estimated.add(TokenUsage(event.data["input_tokens"], event.data["output_tokens"]))
    if not (usage.input_tokens or usage.output_tokens):
        usage = estimated
    await WorkspaceScopedRepository(session, workspace_id, m.CostLedger).add(
        call_id=None,
        twilio_minutes=Decimal(0),
        twilio_cost=Decimal(0),
        llm_tokens=usage.input_tokens + usage.output_tokens,
        llm_cost=_token_cost(settings, "fast", usage).quantize(USD_PRECISION),
        breakdown={
            "source": "heckler_preview",
            "preview_id": preview_id,
            "heckler_id": heckler_id,
            "fast": asdict(usage),
        },
    )
