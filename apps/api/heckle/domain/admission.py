"""Decide whether a run may reserve call capacity and budget."""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from heckle.domain.models import Agent, AuthorisationKind
from heckle.telephony.numbers import NumberError, normalise_number


class Refusal(StrEnum):
    NOT_AUTHORISED_NUMBER = "not_authorised_number"
    BLOCKED_NUMBER = "blocked_number"
    CONCURRENCY_LIMIT = "concurrency_limit"
    MONTHLY_MINUTE_LIMIT = "monthly_minute_limit"
    BUDGET_EXCEEDED = "budget_exceeded"


@dataclass(frozen=True)
class AdmissionContext:
    workspace_id: str
    concurrent_calls: int
    active_calls: int
    monthly_minutes: int
    used_minutes: Decimal


@dataclass(frozen=True)
class DialPlan:
    calls: int
    minutes: Decimal
    budget_cents: int
    estimated_cost_cents: int


def check_can_dial(ctx: AdmissionContext, agent: Agent, run: DialPlan) -> Refusal | None:
    if (
        agent.workspace_id != ctx.workspace_id
        or agent.authorisation_kind not in (AuthorisationKind.OWNED, AuthorisationKind.PERMISSION)
        or not agent.authorisation_attested_by
    ):
        return Refusal.NOT_AUTHORISED_NUMBER
    try:
        normalise_number(agent.phone_number)
    except NumberError:
        return Refusal.BLOCKED_NUMBER
    if ctx.active_calls + run.calls > ctx.concurrent_calls:
        return Refusal.CONCURRENCY_LIMIT
    if ctx.used_minutes + run.minutes > ctx.monthly_minutes:
        return Refusal.MONTHLY_MINUTE_LIMIT
    if run.budget_cents < run.estimated_cost_cents:
        return Refusal.BUDGET_EXCEEDED
    return None
