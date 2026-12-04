"""Run one authorised Twilio call through Heckle's normal workers."""

import argparse
import asyncio
from datetime import UTC, datetime
from urllib.parse import urlsplit, urlunsplit

import httpx
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.api import schemas as s
from heckle.api.auth import RequestContext
from heckle.api.call_data import call_view
from heckle.api.common import lock_workspace
from heckle.api.errors import ApiError
from heckle.api.main import create_app
from heckle.api.runs import create_run, run_target
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.repo import CallRepository
from heckle.gateway.relay import MAX_CALL_SECONDS
from heckle.telephony.numbers import NumberError, normalise_number
from heckle.workers.status import TERMINAL


def require_configuration(settings: Settings) -> None:
    required = {
        "TWILIO_ACCOUNT_SID": settings.twilio_account_sid,
        "TWILIO_AUTH_TOKEN": settings.twilio_auth_token.get_secret_value(),
        "TWILIO_CALLER_ID": settings.twilio_caller_id,
        "RELAY_TOKEN_SECRET": settings.relay_token_secret.get_secret_value(),
        "TWILIO_SMOKE_WORKSPACE_ID": settings.twilio_smoke_workspace_id,
        "TWILIO_SMOKE_AGENT_VERSION_ID": settings.twilio_smoke_agent_version_id,
        "TWILIO_SMOKE_SCENARIO_ID": settings.twilio_smoke_scenario_id,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise SystemExit(f"Set {', '.join(missing)} in .env. See apps/api/README.md for setup.")
    if settings.telephony_mode != "twilio":
        raise SystemExit("Set TELEPHONY_MODE=twilio on the API, gateway, and workers.")
    if settings.environment != "dev" and not (
        settings.r2_endpoint and settings.r2_access_key_id and settings.r2_secret_access_key
    ):
        raise SystemExit("Configure R2 for recordings. See apps/api/README.md.")
    for name, value, scheme in (
        ("PUBLIC_BASE_URL", settings.public_base_url, "https"),
        ("GATEWAY_PUBLIC_WSS", settings.gateway_public_wss, "wss"),
    ):
        url = urlsplit(value)
        if (
            url.scheme != scheme
            or not url.hostname
            or url.hostname in {"localhost", "127.0.0.1", "::1"}
        ):
            raise SystemExit(f"Set {name} to a publicly reachable {scheme.upper()} URL.")
    if normalise_number(settings.twilio_caller_id) != settings.twilio_caller_id:
        raise SystemExit("Set TWILIO_CALLER_ID to your voice-capable Twilio number in E.164.")


async def smoke(settings: Settings, phone: str) -> int:
    gateway = urlsplit(settings.gateway_public_wss)
    gateway_http = urlunsplit(gateway._replace(scheme="https"))
    async with httpx.AsyncClient(timeout=5) as client:
        for base in dict.fromkeys((settings.public_base_url, gateway_http)):
            (await client.get(f"{base.rstrip('/')}/health/ready")).raise_for_status()

    app = create_app(settings)
    ctx = RequestContext(
        settings.twilio_smoke_workspace_id, "twilio_smoke", "admin", settings.billing_default_plan
    )
    body = s.RunCreate(
        agent_version_id=settings.twilio_smoke_agent_version_id,
        scenario_id=settings.twilio_smoke_scenario_id,
        budget_cents=3
        * max(settings.estimated_cents_per_minute, settings.telephony_price_per_minute_cents),
        max_call_duration_ms=MAX_CALL_SECONDS * 1000,
        confirm=True,
    )
    async with app.router.lifespan_context(app):
        sessions: async_sessionmaker[AsyncSession] = app.state.sessions
        async with sessions.begin() as session:
            # Agent edits use this lock too. The dial worker rechecks the saved number.
            await lock_workspace(session, ctx)
            agent, _, _ = await run_target(session, ctx, body)
            if agent.phone_number != phone:
                raise SystemExit("--to must match the authorised workspace agent's number.")
            run = await create_run(body, Request({"type": "http", "app": app}), session, ctx)
            assert isinstance(run, s.Run)
            (summary,) = run.calls
        print(f"Queued call {summary.id}.")
        async with asyncio.timeout(300 + settings.recording_wait_seconds):
            while True:
                async with sessions() as session:
                    call = await CallRepository(session, ctx.workspace_id).get(summary.id)
                    assert call is not None
                    awaiting_voicemail_duration = (
                        call.status == m.CallStatus.VOICEMAIL
                        and call.provider_duration_seconds is None
                        and call.ended_at is not None
                        and (datetime.now(UTC) - call.ended_at).total_seconds()
                        < settings.recording_wait_seconds
                    )
                    if call.status in TERMINAL and not awaiting_voicemail_duration:
                        view = await call_view(session, call, settings)
                        break
                await asyncio.sleep(2)
    receipts = [claim.receipt for claim in view.claims] + [
        verdict.receipt for verdict in view.verdicts if verdict.receipt is not None
    ]
    snippets = {
        quote.turn_id for receipt in receipts for quote in receipt.evidence if quote.snippet
    }
    print(
        f"Status {view.status}, duration {view.duration_ms} ms, "
        f"agent latency p50 {view.metrics.agent_latency_p50_ms} ms, "
        f"p95 {view.metrics.agent_latency_p95_ms} ms, snippets {len(snippets)}."
    )
    if view.metrics.evidence_timing_reason:
        print(f"Evidence timing detail: {view.metrics.evidence_timing_reason}.")
    return 0 if view.status == m.CallStatus.DONE and view.metrics.evidence_timing == "audio" else 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--to", required=True, help="Authorised destination in E.164")
    args = parser.parse_args()
    settings = Settings()
    try:
        require_configuration(settings)
        raise SystemExit(asyncio.run(smoke(settings, normalise_number(args.to))))
    except NumberError as exc:
        raise SystemExit(str(exc)) from exc
    except ApiError as exc:
        raise SystemExit(exc.body.message) from exc
    except httpx.HTTPError as exc:
        raise SystemExit(f"Public readiness check failed. {exc}") from exc
    except TimeoutError as exc:
        raise SystemExit(
            "Timed out waiting for the call and recording. Check worker logs."
        ) from exc


if __name__ == "__main__":
    main()
