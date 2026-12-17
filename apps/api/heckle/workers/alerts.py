"""Validate alert destinations, enqueue notifications, and deliver signed payloads."""

import asyncio
import hashlib
import hmac
import json
from datetime import UTC, datetime
from time import time
from typing import Any, Literal

import httpx
import structlog
from arq import Retry
from arq.connections import ArqRedis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.api.auth import workspace_entitlements
from heckle.api.errors import ApiError
from heckle.core.config import Settings
from heckle.core.outbound import UnsafeTarget, pinned_post, resolve_target
from heckle.domain import models as m
from heckle.domain.credits import current_grant, usage
from heckle.domain.repo import WorkspaceScopedRepository
from heckle.workers.queue import QUEUE, enqueue

log = structlog.get_logger(__name__)
type AlertEvent = Literal["run.failed", "locked_test.regressed", "ci_check.failed", "credits.low"]
MAX_ATTEMPTS = 5


async def post_alert(channel: m.AlertChannel, payload: dict[str, Any], settings: Settings) -> int:
    url, addresses = await resolve_target(channel.target_url, settings)
    headers = {"Content-Type": "application/json"}
    if channel.kind == "slack":
        fields = [
            str(payload[field]) for field in ("agent", "receipt_headline") if payload.get(field)
        ]
        if payload["event"] == "credits.low":
            fields.append(
                f"{payload['credits_remaining']} of {payload['credits_granted']} credits left"
            )
        text = "\n".join(fields)
        blocks: list[dict[str, Any]] = [
            {"type": "header", "text": {"type": "plain_text", "text": payload["title"]}},
        ]
        if text:
            blocks.append({"type": "section", "text": {"type": "plain_text", "text": text[:3000]}})
        if payload.get("details_url"):
            blocks.append(
                {
                    "type": "actions",
                    "elements": [
                        {
                            "type": "button",
                            "text": {"type": "plain_text", "text": "View details"},
                            "url": payload["details_url"],
                        }
                    ],
                }
            )
        body = json.dumps({"text": payload["title"], "blocks": blocks}).encode()
    else:
        assert channel.signing_secret is not None
        body = json.dumps(payload, separators=(",", ":")).encode()
        ts = str(int(time()))
        signature = hmac.new(
            channel.signing_secret.encode(), ts.encode() + b"." + body, hashlib.sha256
        ).hexdigest()
        headers["X-Heckle-Signature"] = f"t={ts},v1={signature}"

    status, _ = await pinned_post(url, addresses, body, headers, timeout=5)
    return status


async def queue_delivery(
    session: AsyncSession,
    redis: ArqRedis,
    settings: Settings,
    channel: m.AlertChannel,
    event: str,
    event_key: str,
    payload: dict[str, Any],
) -> m.AlertDelivery:
    row = await WorkspaceScopedRepository(session, channel.workspace_id, m.AlertDelivery).add(
        channel_id=channel.id,
        event=event,
        event_key=event_key,
        attempt=1,
        status="queued",
        payload={"event": event, "id": event_key, "workspace_id": channel.workspace_id, **payload},
    )
    try:
        # A run transaction should not wait on an unavailable alert queue.
        async with asyncio.timeout(1):
            await enqueue(
                redis,
                "deliver_alert",
                channel.workspace_id,
                row.id,
                queue=settings.redis_key_prefix + QUEUE,
            )
    except (ApiError, TimeoutError):
        row.status = "queue_failed"
        row.error = "The alert could not be queued."
        log.exception("alert_enqueue_failed", delivery_id=row.id, workspace_id=row.workspace_id)
    return row


async def matching_channels(
    session: AsyncSession,
    settings: Settings,
    workspace_id: str,
    event: AlertEvent,
) -> list[m.AlertChannel]:
    channels = await WorkspaceScopedRepository(session, workspace_id, m.AlertChannel).list(
        m.AlertChannel.enabled.is_(True), m.AlertChannel.events.contains([event])
    )
    if channels:
        workspace = await session.get(m.Workspace, workspace_id)
        if workspace is not None and "alerts" in workspace_entitlements(workspace, settings)[1]:
            return channels
    return []


async def notify_low_credits(
    session: AsyncSession,
    redis: ArqRedis,
    settings: Settings,
    workspace_id: str,
) -> None:
    channels = await matching_channels(session, settings, workspace_id, "credits.low")
    if not channels:
        return
    grant = await current_grant(session, workspace_id, "team")
    if grant.low_alerted_at is not None:
        return
    locked = await session.scalar(
        select(m.CreditGrant)
        .where(
            m.CreditGrant.workspace_id == workspace_id,
            m.CreditGrant.plan == grant.plan,
            m.CreditGrant.starts_at == grant.starts_at,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert locked is not None
    if locked.low_alerted_at is not None:
        return
    used, _ = await usage(session, locked)
    remaining = max(locked.amount - used, 0)
    if remaining * 10 >= locked.amount:
        return
    locked.low_alerted_at = datetime.now(UTC)
    for channel in channels:
        await queue_delivery(
            session,
            redis,
            settings,
            channel,
            "credits.low",
            grant.starts_at.isoformat(),
            {
                "title": "Call credits are running low",
                "credits_remaining": remaining,
                "credits_granted": grant.amount,
                "reset_at": grant.reset_at.isoformat(),
                "details_url": f"{settings.public_web_url.rstrip('/')}/settings#billing",
            },
        )


async def deliver_alert(ctx: dict[str, Any], workspace_id: str, id: str) -> None:
    sessions: async_sessionmaker[AsyncSession] = ctx["sessions"]
    settings: Settings = ctx["settings"]
    async with sessions.begin() as session:
        repo = WorkspaceScopedRepository(session, workspace_id, m.AlertDelivery)
        root = await repo.get(id)
        if root is None:
            # arq can pick up a job before the originating transaction commits.
            if ctx["job_try"] <= 5:
                raise Retry(defer=1)
            return
        previous = await session.scalar(
            select(m.AlertDelivery)
            .where(
                m.AlertDelivery.workspace_id == workspace_id,
                m.AlertDelivery.channel_id == root.channel_id,
                m.AlertDelivery.event == root.event,
                m.AlertDelivery.event_key == root.event_key,
            )
            .order_by(m.AlertDelivery.attempt.desc())
            .limit(1)
        )
        assert previous is not None and root.payload is not None
        if previous.status not in ("queued", "failed", "queue_failed"):
            return
        attempt = previous.attempt + 1 if previous.status == "failed" else previous.attempt
        if attempt > MAX_ATTEMPTS:
            return
        row = (
            root
            if attempt == 1
            else await repo.add(
                channel_id=root.channel_id,
                event=root.event,
                event_key=root.event_key,
                attempt=attempt,
                status="queued",
            )
        )
        channel = await WorkspaceScopedRepository(session, workspace_id, m.AlertChannel).get(
            root.channel_id
        )
        workspace = await session.get(m.Workspace, workspace_id)
        if (
            channel is None
            or not channel.enabled
            or workspace is None
            or "alerts" not in workspace_entitlements(workspace, settings)[1]
            or (root.event != "test" and root.event not in channel.events)
        ):
            row.status = "skipped"
            row.error = None
            return
        try:
            async with asyncio.timeout(15):
                row.response_code = await post_alert(channel, root.payload, settings)
            row.status = "succeeded" if 200 <= row.response_code < 300 else "failed"
            if row.status == "failed":
                row.error = f"The alert destination returned HTTP {row.response_code}."
                log.warning("alert_delivery_rejected", response_code=row.response_code)
            else:
                row.error = None
        except (UnsafeTarget, httpx.HTTPError, TimeoutError) as exc:
            row.status = "failed"
            if isinstance(exc, UnsafeTarget):
                row.error = "The alert destination is unavailable or blocked."
            elif isinstance(exc, TimeoutError):
                row.error = "The alert destination timed out."
            else:
                row.error = "The alert destination could not be reached."
            # HTTP exceptions can include a secret webhook URL.
            log.warning("alert_delivery_failed", error_type=type(exc).__name__)
        failed = row.status == "failed"
    if failed and attempt < MAX_ATTEMPTS:
        raise Retry(defer=2**attempt)
