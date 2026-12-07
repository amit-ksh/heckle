import asyncio
import hashlib
import hmac
import json
import socket
import sys
from decimal import Decimal

import httpx
import pytest
from arq import Retry
from arq.worker import Worker
from pydantic import SecretStr
from sqlalchemy import select
from test_api import api as api
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.credits import current_grant
from heckle.domain.demo import seed_demo
from heckle.telephony.simulated import SimulatedTelephony
from heckle.workers import alerts
from heckle.workers.queue import job_key
from heckle.workers.worker import worker_options

KEYS = "/workspace/api-keys"
CHANNELS = "/workspace/alert-channels"
CHECKS = "/ci/checks"
TEAM = {"pla": "o:team", "fea": "o:ci_gate,o:alerts,o:custom_hecklers,o:security_pack"}


@pytest.fixture
def team(api):
    _, headers, _, settings = api
    settings.api_key_pepper = SecretStr("local-ci-pepper")
    settings.public_web_url = "https://web.example"
    return headers(**TEAM)


async def create_key(client, auth):
    response = await client.post(KEYS, headers=auth, json={"name": "GitHub"})
    assert response.status_code == 201, response.text
    key = response.json()
    return key, {"Authorization": f"Bearer {key['key']}"}


async def create_channel(client, auth, event="run.failed", **overrides):
    response = await client.post(
        CHANNELS,
        headers=auth,
        json={
            "name": event,
            "kind": "webhook",
            "target_url": "http://127.0.0.1:9000/hooks/private?token=secret",
            "events": [event],
            **overrides,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def workspace_id(session):
    return await session.scalar(
        select(m.Workspace.id).where(m.Workspace.clerk_org_id == "org_alpha")
    )


async def test_api_key_lifecycle_and_entitlements(api, sessions, team):
    client, headers, _, settings = api
    key, bearer = await create_key(client, team)
    secret = key["key"]
    assert len(secret) == 40 and key["prefix"] == secret[:8] == "hk_live_"
    assert key["last_used_at"] is None
    listed = await client.get(KEYS, headers=team)
    assert listed.json() == [{k: v for k, v in key.items() if k != "key"}]
    assert (await client.get(KEYS, headers=bearer)).status_code == 401
    workspace = await client.get("/workspace", headers=bearer)
    assert workspace.status_code == 200
    assert workspace.json()["plan"] == "team"
    assert (await client.patch("/workspace", headers=bearer, json={})).status_code == 401
    fake = {"Authorization": f"Bearer hk_live_{'a' * 32}"}
    path = f"{CHECKS}/ci_{'0' * 26}"
    assert (await client.get(path, headers=fake)).status_code == 401
    assert (await client.get(path, headers=bearer)).status_code == 404

    for plan in ("free", "pro"):
        denied = await client.post(KEYS, headers=headers(pla=f"o:{plan}"), json={"name": "CI"})
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "feature_required"
        assert (await client.get("/workspace", headers=bearer)).status_code == 403
        assert (await client.get(path, headers=bearer)).json()["error"][
            "code"
        ] == "feature_required"
    for role in ("member", "viewer"):
        member = headers(user=f"user_{role}", o={"id": "org_alpha", "rol": role}, **TEAM)
        denied = await client.post(KEYS, headers=member, json={"name": "CI"})
        assert denied.status_code == 403 and denied.json()["error"]["code"] == "forbidden"

    other = headers(org="org_other", **TEAM)
    assert (await client.get(KEYS, headers=other)).json() == []
    assert (await client.delete(f"{KEYS}/{key['id']}", headers=other)).status_code == 404
    assert (await client.delete(f"{KEYS}/{key['id']}", headers=team)).status_code == 204
    assert (await client.get(path, headers=bearer)).status_code == 401
    assert (await client.get("/workspace", headers=bearer)).status_code == 401
    async with sessions() as session:
        scope = await workspace_id(session)
        row = await session.scalar(select(m.ApiKey).where(m.ApiKey.workspace_id == scope))
        assert row.revoked_at is not None
        assert (
            row.secret_hash
            == hmac.new(
                settings.api_key_pepper.get_secret_value().encode(), secret.encode(), hashlib.sha256
            ).hexdigest()
        )
        audit = await session.scalars(
            select(m.AuditLog.action).where(
                m.AuditLog.workspace_id == scope, m.AuditLog.target == key["id"]
            )
        )
        assert set(audit) == {"api_key.created", "api_key.revoked"}


@pytest.fixture
async def locked_agent(api, sessions, team):
    client, _, _, _ = api
    await client.get("/workspace", headers=team)
    async with sessions.begin() as session:
        await seed_demo(session, await workspace_id(session))
    agents = (await client.get("/agents", headers=team)).json()["items"]
    agent = agents[0]["id"]
    response = await client.post(
        f"/agents/{agent}/authorise", headers=team, json={"kind": "owned", "attested": True}
    )
    assert response.status_code == 200, response.text
    locked = (await client.get("/locked-tests", headers=team, params={"agent_id": agent})).json()
    return agent, locked["items"][0]["id"]


async def work(api, sessions, *queues):
    client, _, _, settings = api
    queue = client._transport.app.state.queue_name
    for suffix in queues:
        worker = Worker(
            **worker_options(settings, sessions, queue_name=queue + suffix),
            burst=True,
            poll_delay=0.01,
            handle_signals=sys.platform == "win32",
        )
        try:
            await worker.async_run()
            assert worker.jobs_failed == 0
        finally:
            await worker.close()


async def test_ci_replay_alerts_and_connection_failure(
    api, sessions, team, locked_agent, monkeypatch
):
    client, headers, _, settings = api
    settings.environment = "dev"
    agent, locked = locked_agent
    _, bearer = await create_key(client, team)

    events = ("run.failed", "locked_test.regressed", "ci_check.failed", "credits.low")
    channels = {event: await create_channel(client, team, event) for event in events}
    await create_channel(client, team, "ci_check.failed", name="Disabled", enabled=False)
    posted = []

    async def capture(channel, payload, settings):
        posted.append((channel.id, payload))
        return 200

    monkeypatch.setattr(alerts, "post_alert", capture)

    async def check(key, **body):
        return await client.post(
            CHECKS, headers={**bearer, "Idempotency-Key": key}, json={"agent_id": agent, **body}
        )

    first, second = await asyncio.gather(
        check("first", commit_sha="abc"), check("first", commit_sha="abc")
    )
    assert first.status_code == second.status_code == 202, first.text
    assert first.json() == second.json()
    queued = first.json()
    assert queued == {
        "id": queued["id"],
        "status": "queued",
        "run_id": queued["run_id"],
        "details_url": f"https://web.example/runs/{queued['run_id']}",
    }
    path = f"{CHECKS}/{queued['id']}"
    assert (await client.get(path, headers=bearer)).json()["status"] == "queued"
    other = headers(org="org_other", **TEAM)
    assert (await client.get(path, headers=other)).status_code == 404
    assert (await client.post(CHECKS, headers=other, json={"agent_id": agent})).status_code == 404
    assert (await client.get(KEYS, headers=team)).json()[0]["last_used_at"] is not None
    await work(api, sessions, "", ":analysis")
    passed = (await client.get(path, headers=bearer)).json()
    assert passed["status"] == "passed", passed
    assert [(r["locked_test_id"], r["status"]) for r in passed["results"]] == [(locked, "passed")]
    assert passed["actual_cost_cents"] == 0 and not posted
    assert (await check("first")).json() == queued

    updated = await client.patch(
        f"/agents/{agent}", headers=team, json={"simulated_agent_bug": True}
    )
    assert updated.status_code == 200
    failed_check = await check("failed", locked_test_ids=[locked, locked])
    assert failed_check.status_code == 202, failed_check.text
    await work(api, sessions, "", ":analysis")
    failed = (await client.get(f"{CHECKS}/{failed_check.json()['id']}", headers=bearer)).json()
    assert failed["status"] == "failed", failed
    assert len(failed["results"]) == 1 and failed["results"][0]["status"] == "regressed"
    headline = failed["results"][0]["receipt_headline"]
    assert headline and "View the run" in failed["summary_markdown"]
    assert {(channel_id, data["event"]) for channel_id, data in posted} == {
        (channels[event]["id"], event) for event in events[:-1]
    }
    assert len(posted) == 3
    assert all(payload["receipt_headline"] == headline for _, payload in posted)

    async def no_answer(self, call, sid):
        await self.callback(call, sid, "no-answer")

    monkeypatch.setattr(SimulatedTelephony, "_relay", no_answer)
    broken = await check("no-answer")
    await work(api, sessions, "", ":analysis")
    error = (await client.get(f"{CHECKS}/{broken.json()['id']}", headers=bearer)).json()
    assert error["status"] == "error" and error["reason"]["code"] == "no_answer"
    assert error["results"] == [] and len(posted) == 3
    async with sessions() as session:
        scope = await workspace_id(session)
        stored = await session.scalar(
            select(m.CiCheck).where(m.CiCheck.workspace_id == scope, m.CiCheck.id == queued["id"])
        )
        assert stored.commit_sha == "abc"


async def test_ci_admission_refusal_is_persisted(api, sessions, team, locked_agent):
    client, _, _, settings = api
    settings.telephony_mode = "twilio"
    async with sessions.begin() as session:
        scope = await workspace_id(session)
        grant = await current_grant(session, scope, "team")
        grant.amount = 1
        debit = await session.scalar(
            select(m.CostLedger)
            .where(m.CostLedger.workspace_id == scope, m.CostLedger.call_id.is_not(None))
            .limit(1)
        )
        debit.twilio_minutes = Decimal(1)
    agent, _ = locked_agent
    response = await client.post(
        CHECKS, headers={**team, "Idempotency-Key": "credits"}, json={"agent_id": agent}
    )
    assert response.status_code == 202, response.text
    refused = response.json()
    assert refused["status"] == "error" and refused["run_id"] is None
    result = (await client.get(f"{CHECKS}/{refused['id']}", headers=team)).json()
    assert result["reason"]["code"] == "insufficient_credits"
    assert result["reason"]["details"]["remaining"] == 0
    replay = await client.post(
        CHECKS, headers={**team, "Idempotency-Key": "credits"}, json={"agent_id": agent}
    )
    assert replay.json() == refused


async def test_alert_channel_api_delivery_and_retry(api, sessions, team, monkeypatch):
    client, headers, _, settings = api
    for target in (
        "http://localhost:9000",
        "http://127.0.0.1:9000",
        "http://[::1]",
        "http://10.0.0.1",
        "http://169.254.169.254",
        "http://[::ffff:127.0.0.1]",
        "file:///etc/passwd",
        "http://user:password@example.com",
    ):
        rejected = await client.post(
            CHANNELS,
            headers=team,
            json={
                "kind": "webhook",
                "name": "Unsafe",
                "events": ["run.failed"],
                "target_url": target,
            },
        )
        assert rejected.status_code == 422, (target, rejected.text)
        assert rejected.json()["error"]["code"] == "invalid_alert_target"

    denied = await client.get(CHANNELS, headers=headers(pla="o:pro"))
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "feature_required"
    member = headers(user="user_tester", o={"id": "org_alpha", "rol": "member"}, **TEAM)
    assert (await client.get(CHANNELS, headers=member)).status_code == 403

    settings.environment = "dev"
    webhook = await create_channel(client, team)
    slack = await create_channel(client, team, kind="slack")
    assert webhook["signing_secret"] and slack["signing_secret"] is None
    assert webhook["target_url"] == "http://127.0.0.1:9000/***"
    listed = (await client.get(CHANNELS, headers=team)).json()
    assert all("signing_secret" not in item for item in listed)
    assert all("private" not in item["target_url"] for item in listed)

    site_requests = []
    client_type = httpx.AsyncClient

    def receive(req):
        site_requests.append(req)
        return httpx.Response(200 if len(site_requests) <= 2 else 502)

    def stub_client(**kwargs):
        assert not kwargs["follow_redirects"] and not kwargs["trust_env"]
        return client_type(transport=httpx.MockTransport(receive), **kwargs)

    monkeypatch.setattr(alerts.httpx, "AsyncClient", stub_client)
    app = client._transport.app
    for channel in (webhook, slack):
        response = await client.post(f"{CHANNELS}/{channel['id']}/test", headers=team)
        assert response.status_code == 202, response.text
    await work(api, sessions, ":analysis")
    hook_request = next(req for req in site_requests if "X-Heckle-Signature" in req.headers)
    parts = dict(
        item.split("=", 1) for item in hook_request.headers["X-Heckle-Signature"].split(",")
    )
    expected = hmac.new(
        webhook["signing_secret"].encode(),
        parts["t"].encode() + b"." + hook_request.content,
        hashlib.sha256,
    ).hexdigest()
    assert hmac.compare_digest(parts["v1"], expected)
    slack_request = next(req for req in site_requests if "X-Heckle-Signature" not in req.headers)
    blocks = json.loads(slack_request.content)["blocks"]
    assert (
        blocks[0]["type"] == "header"
        and blocks[-1]["elements"][0]["url"] == settings.public_web_url
    )

    response = await client.post(f"{CHANNELS}/{webhook['id']}/test", headers=team)
    delivery = response.json()["delivery_id"]
    async with sessions() as session:
        scope = await workspace_id(session)
    ctx = {"sessions": sessions, "settings": settings}
    for attempt in range(1, 6):
        ctx["job_try"] = attempt
        if attempt < 5:
            with pytest.raises(Retry) as retry:
                await alerts.deliver_alert(ctx, scope, delivery)
            assert retry.value.defer_score == 1000 * 2**attempt
        else:
            await alerts.deliver_alert(ctx, scope, delivery)
    await alerts.deliver_alert(ctx, scope, delivery)
    assert len(site_requests) == 7
    async with sessions() as session:
        rows = (
            await session.scalars(
                select(m.AlertDelivery)
                .where(
                    m.AlertDelivery.workspace_id == scope,
                    m.AlertDelivery.channel_id == webhook["id"],
                    m.AlertDelivery.status == "failed",
                )
                .order_by(m.AlertDelivery.attempt)
            )
        ).all()
        assert [(row.attempt, row.response_code) for row in rows] == [(i, 502) for i in range(1, 6)]
        assert {row.error for row in rows} == {"The alert destination returned HTTP 502."}

    pending = await client.post(f"{CHANNELS}/{webhook['id']}/test", headers=team)
    updated = await client.patch(
        f"{CHANNELS}/{webhook['id']}", headers=team, json={"enabled": False, "name": "Paused"}
    )
    assert updated.status_code == 200 and not updated.json()["enabled"]
    assert updated.json()["signing_secret"] is None
    assert (await client.post(f"{CHANNELS}/{webhook['id']}/test", headers=team)).status_code == 409
    await alerts.deliver_alert(ctx, scope, pending.json()["delivery_id"])
    assert len(site_requests) == 7
    other = headers(org="org_other", **TEAM)
    assert (await client.delete(f"{CHANNELS}/{webhook['id']}", headers=other)).status_code == 404
    assert (await client.delete(f"{CHANNELS}/{webhook['id']}", headers=team)).status_code == 204
    async with sessions() as session:
        audit = await session.scalars(
            select(m.AuditLog.action).where(
                m.AuditLog.workspace_id == scope, m.AuditLog.target == webhook["id"]
            )
        )
        assert set(audit) == {
            "alert_channel.created",
            "alert_channel.updated",
            "alert_channel.deleted",
        }
    assert (
        await app.state.redis.zscore(
            f"{app.state.queue_name}:analysis",
            job_key("deliver_alert", scope, delivery, queue=app.state.queue_name),
        )
        is not None
    )


async def test_public_webhook_pins_dns_and_preserves_tls_hostname(monkeypatch):
    settings = Settings(_env_file=None)
    loop = asyncio.get_running_loop()
    answers = ["93.184.216.34"]

    async def lookup(host, port, **kwargs):
        assert host == "hooks.example"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (addr, port)) for addr in answers]

    async def receive(request):
        assert request.url.host == answers[0]
        assert request.headers["host"] == "hooks.example:8443"
        assert request.extensions["sni_hostname"] == "hooks.example"
        return httpx.Response(307, headers={"Location": "http://127.0.0.1/"})

    monkeypatch.setattr(loop, "getaddrinfo", lookup)
    client_type = httpx.AsyncClient
    monkeypatch.setattr(
        alerts.httpx,
        "AsyncClient",
        lambda **kwargs: client_type(transport=httpx.MockTransport(receive), **kwargs),
    )
    channel = m.AlertChannel(target_url="https://hooks.example:8443/path", kind="slack")
    assert (
        await alerts.post_alert(
            channel,
            {"event": "run.failed", "title": "A", "agent": "T1", "receipt_headline": "quote"},
            settings,
        )
        == 307
    )

    answers.append("10.0.0.1")
    with pytest.raises(alerts.UnsafeTarget):
        await alerts.post_alert(channel, {"title": "A"}, settings)


async def test_low_credits_alert_once_at_under_ten_percent(api, sessions, team, locked_agent):
    client, _, _, settings = api
    settings.environment = "dev"
    app = client._transport.app
    channel = await create_channel(client, team, "credits.low")
    async with sessions.begin() as session:
        scope = await workspace_id(session)
        grant = await current_grant(session, scope, "team")
        grant.amount = 10
        debit = await session.scalar(
            select(m.CostLedger)
            .where(
                m.CostLedger.workspace_id == scope,
                m.CostLedger.call_id.is_not(None),
            )
            .limit(1)
        )
        # Measure the threshold with a single ledger row in this period.
        other = await session.scalars(
            select(m.CostLedger).where(
                m.CostLedger.workspace_id == scope, m.CostLedger.id != debit.id
            )
        )
        for row in other:
            row.twilio_minutes = Decimal(0)
        debit.twilio_minutes = Decimal(9)
        await alerts.notify_low_credits(session, app.state.redis, settings, scope)
        assert grant.low_alerted_at is None
        debit.twilio_minutes = Decimal(10)
        await alerts.notify_low_credits(session, app.state.redis, settings, scope)
        assert grant.low_alerted_at is not None

    await create_channel(client, team, "credits.low", name="Added mid-period")
    async with sessions.begin() as session:
        await alerts.notify_low_credits(session, app.state.redis, settings, scope)
        rows = (
            await session.scalars(
                select(m.AlertDelivery).where(
                    m.AlertDelivery.workspace_id == scope, m.AlertDelivery.event == "credits.low"
                )
            )
        ).all()
        assert len(rows) == 1 and rows[0].channel_id == channel["id"]
        assert rows[0].payload["credits_remaining"] == 0
