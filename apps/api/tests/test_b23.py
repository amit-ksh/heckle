import asyncio
import json
import socket
import sys
from types import SimpleNamespace

import httpx
import pytest
from alembic import command
from alembic.config import Config
from arq.worker import Worker
from pydantic import SecretStr
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from test_api import api as api
from test_data_model import CONFIG_PATH
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.core import outbound
from heckle.core.config import Settings
from heckle.core.secrets import decrypt_secret
from heckle.domain import models as m
from heckle.domain.credits import current_grant, usage
from heckle.domain.repo import AgentRepository
from heckle.tools import fake_chatbot
from heckle.workers.worker import worker_options

KEY = "Bearer sk-test-secret-1234567890"
URL = "https://chat.example/openai"
SIMPLE_URL = "https://chat.example/simple"


@pytest.fixture
async def chatbot(monkeypatch):
    """Send every outbound chat request to the in-process demo chatbot, recording requests."""
    seen: list[httpx.Request] = []
    behaviour: dict = {"handler": None}

    async def default(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if behaviour["handler"]:
            result = behaviour["handler"](request)
            result = await result if asyncio.iscoroutine(result) else result
            if result is not None:
                return result
        transport = httpx.ASGITransport(app=fake_chatbot.app)
        async with httpx.AsyncClient(transport=transport, base_url="https://chat.example") as c:
            return await c.request(
                request.method,
                request.url.raw_path.decode(),
                content=request.content,
                headers=request.headers,
            )

    def factory(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(default), **kwargs)

    module = SimpleNamespace(**vars(httpx))
    module.AsyncClient = factory
    monkeypatch.setattr(outbound, "httpx", module)

    loop = asyncio.get_running_loop()
    real = loop.getaddrinfo
    resolved = {"address": "93.184.216.34"}

    async def lookup(host, port, **kwargs):
        if not host.endswith(".example"):
            return await real(host, port, **kwargs)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (resolved["address"], port))]

    monkeypatch.setattr(loop, "getaddrinfo", lookup)
    return SimpleNamespace(seen=seen, behaviour=behaviour, resolved=resolved)


def chat_agent(url=URL, **chat):
    return {
        "name": "Support bot",
        "description": "Books synthetic clinic appointments",
        "channel": "chat",
        "chat": {"url": url, **chat},
    }


async def make_agent(client, headers, settings, authorise=True, **kwargs):
    settings.api_key_pepper = SecretStr("p" * 40)
    response = await client.post("/agents", headers=headers, json=chat_agent(**kwargs))
    assert response.status_code == 201, response.text
    agent = response.json()
    if authorise:
        done = await client.post(
            f"/agents/{agent['id']}/authorise",
            headers=headers,
            json={"kind": "owned", "attested": True},
        )
        assert done.status_code == 200, done.text
    return agent


async def test_create_validation(api, chatbot):
    client, headers, _, settings = api
    auth = headers()
    base = {"name": "A", "description": "d"}
    for body in (
        base | {"channel": "voice", "phone_number": "+14155550142", "chat": {"url": URL}},
        base | {"channel": "voice"},
        base | {"channel": "chat"},
        base | {"channel": "chat", "chat": {"url": URL}, "phone_number": "+14155550142"},
        base | {"channel": "chat", "chat": {"url": URL, "format": "xml"}},
    ):
        response = await client.post("/agents", headers=auth, json=body)
        assert response.status_code == 422, body
        assert response.json()["error"]["code"] == "validation_error"
    voice = await client.post("/agents", headers=auth, json=base | {"phone_number": "+14155550142"})
    assert voice.status_code == 201
    assert voice.json()["channel"] == "voice" and voice.json()["chat"] is None
    for url in ("http://chat.example/x", "https://user:pw@chat.example/x", "not a url"):
        response = await client.post("/agents", headers=auth, json=chat_agent(url))
        assert response.status_code == 422, url
    settings.api_key_pepper = SecretStr("")
    response = await client.post("/agents", headers=auth, json=chat_agent(auth_header="Bearer x"))
    assert response.status_code == 422
    assert "API_KEY_PEPPER" in response.json()["error"]["message"]
    ok = await client.post("/agents", headers=auth, json=chat_agent())
    assert ok.status_code == 201 and ok.json()["phone_number"] is None
    assert ok.json()["chat"] == {"url": URL, "format": "openai", "model": None, "has_auth": False}


async def test_private_addresses_refused_when_saved_and_when_sent(api, chatbot, monkeypatch):
    client, headers, _, settings = api
    auth = headers()
    agent = await make_agent(client, auth, settings)

    chatbot.resolved["address"] = "10.0.0.5"
    refused = await client.post("/agents", headers=auth, json=chat_agent())
    assert refused.status_code == 422
    # Resolution is checked again on every request, not only when the agent was saved.
    sent = await client.post(
        f"/agents/{agent['id']}/chat-message",
        headers=auth,
        json={"messages": [{"role": "user", "content": "hi"}]},
    )
    assert sent.status_code == 502 and sent.json()["error"]["code"] == "chat_agent_error"
    assert chatbot.seen == []


@pytest.mark.parametrize("header", ["Bearer a\nX-Evil: 1", "Bearer caf\u00e9"])
async def test_auth_header_must_be_one_plain_line(api, chatbot, header):
    client, headers, *_ = api
    response = await client.post("/agents", headers=headers(), json=chat_agent(auth_header=header))
    assert response.status_code == 422
    assert "plain characters" in response.json()["error"]["message"]
    assert "Bearer" not in response.text


async def test_auth_header_is_write_only(api, chatbot, sessions):
    client, headers, _, settings = api
    auth = headers()
    agent = await make_agent(client, auth, settings, auth_header=KEY)
    assert agent["chat"]["has_auth"] is True
    pages = [
        agent,
        (await client.get(f"/agents/{agent['id']}", headers=auth)).json(),
        (await client.get("/agents", headers=auth)).json(),
    ]
    for page in pages:
        assert "sk-test-secret" not in json.dumps(page)
    async with sessions() as session:
        row = await session.get(m.Agent, agent["id"])
        assert row.chat_auth_encrypted and "sk-test-secret" not in row.chat_auth_encrypted
        assert decrypt_secret(settings, row.chat_auth_encrypted) == KEY
        audit = (await session.scalars(select(m.AuditLog.details))).all()
        assert "sk-test-secret" not in json.dumps(audit, default=str)
        assert any(entry and entry.get("chat_url") == URL for entry in audit)
    chat = {"url": URL, "format": "openai"}
    # Omitting the key keeps it; a new path on the same host keeps it too.
    kept = await client.patch(
        f"/agents/{agent['id']}",
        headers=auth,
        json={"chat": {**chat, "url": "https://chat.example/other"}},
    )
    assert kept.json()["chat"]["has_auth"] is True
    # A different host drops it, and the attestation with it.
    moved = await client.patch(
        f"/agents/{agent['id']}", headers=auth, json={"chat": {**chat, "url": "https://x.example/"}}
    )
    assert moved.json()["chat"]["has_auth"] is False and moved.json()["authorisation"] is None
    # A new key in the same request as a new origin is kept.
    replaced = await client.patch(
        f"/agents/{agent['id']}",
        headers=auth,
        json={"chat": {**chat, "url": "https://y.example/", "auth_header": KEY}},
    )
    assert replaced.json()["chat"]["has_auth"] is True
    cleared = await client.patch(
        f"/agents/{agent['id']}",
        headers=auth,
        json={"chat": {**chat, "url": "https://y.example/", "auth_header": None}},
    )
    assert cleared.json()["chat"]["has_auth"] is False
    voice = await client.post(
        "/agents",
        headers=auth,
        json={"name": "V", "description": "d", "phone_number": "+14155550142"},
    )
    changed = await client.patch(
        f"/agents/{voice.json()['id']}", headers=auth, json={"chat": {"url": URL}}
    )
    assert changed.status_code == 422


async def test_chat_message_both_formats_and_key(api, chatbot):
    client, headers, _, settings = api
    auth = headers()
    openai = await make_agent(client, auth, settings, auth_header=KEY, model="my-model")
    simple = await make_agent(client, auth, settings, url=SIMPLE_URL, format="simple")
    body = {
        "messages": [
            {"role": "user", "content": "I'd like a cleaning appointment Tuesday at 3 PM."},
            {"role": "assistant", "content": "Sure."},
            {"role": "user", "content": "Could you repeat the final booking for me?"},
        ]
    }
    first = await client.post(f"/agents/{openai['id']}/chat-message", headers=auth, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["reply"] and first.json()["latency_ms"] >= 0
    sent = chatbot.seen[-1]
    assert sent.headers["authorization"] == KEY
    payload = json.loads(sent.content)
    assert payload["model"] == "my-model" and payload["stream"] is False
    assert [m["role"] for m in payload["messages"]] == ["user", "assistant", "user"]
    second = await client.post(f"/agents/{simple['id']}/chat-message", headers=auth, json=body)
    assert second.status_code == 200 and second.json()["reply"]
    payload = json.loads(chatbot.seen[-1].content)
    assert payload["message"] == body["messages"][-1]["content"] and payload["session_id"]
    assert "authorization" not in chatbot.seen[-1].headers

    for bad in (
        {"messages": []},
        {"messages": [{"role": "assistant", "content": "x"}]},
        {"messages": [{"role": "user", "content": "x" * 4001}]},
        {"messages": [{"role": "user", "content": "x"}] * 21},
    ):
        response = await client.post(f"/agents/{openai['id']}/chat-message", headers=auth, json=bad)
        assert response.status_code == 422

    voice = await client.post(
        "/agents",
        headers=auth,
        json={"name": "V", "description": "d", "phone_number": "+14155550142"},
    )
    response = await client.post(
        f"/agents/{voice.json()['id']}/chat-message", headers=auth, json=body
    )
    assert response.status_code == 422
    unattested = await make_agent(client, auth, settings, authorise=False)
    response = await client.post(
        f"/agents/{unattested['id']}/chat-message", headers=auth, json=body
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "not_authorised_number"


@pytest.mark.parametrize(
    ("handler", "expect"),
    [
        (lambda r: httpx.Response(500, text="secret body sk-test-secret"), "HTTP 500"),
        (lambda r: httpx.Response(307, headers={"Location": "http://127.0.0.1/"}), "HTTP 307"),
        (lambda r: httpx.Response(200, text="not json"), "expected format"),
        (lambda r: httpx.Response(200, json={"choices": []}), "expected format"),
        (lambda r: httpx.Response(200, content=b"x" * (300 * 1024)), "too large"),
        (lambda r: (_ for _ in ()).throw(httpx.ConnectError("boom sk-test-secret")), "connect"),
        (lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow")), "didn't reply"),
    ],
)
async def test_chat_message_failures_are_plain_and_leak_nothing(api, chatbot, handler, expect):
    client, headers, _, settings = api
    auth = headers()
    agent = await make_agent(client, auth, settings, auth_header=KEY)
    chatbot.behaviour["handler"] = handler
    response = await client.post(
        f"/agents/{agent['id']}/chat-message",
        headers=auth,
        json={"messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 502, response.text
    error = response.json()["error"]
    assert error["code"] == "chat_agent_error" and expect in error["message"]
    assert "secret" not in response.text and "127.0.0.1" not in response.text


async def test_reply_text_is_capped_and_timeouts_apply(api, chatbot, monkeypatch):
    client, headers, _, settings = api
    auth = headers()
    agent = await make_agent(client, auth, settings)
    chatbot.behaviour["handler"] = lambda r: httpx.Response(
        200, json={"choices": [{"message": {"content": "y" * 20000}}]}
    )
    body = {"messages": [{"role": "user", "content": "hi"}]}
    response = await client.post(f"/agents/{agent['id']}/chat-message", headers=auth, json=body)
    assert len(response.json()["reply"]) == 8192

    from heckle.telephony import chatclient

    async def slow(request):
        await asyncio.sleep(5)

    monkeypatch.setattr(chatclient, "CHAT_TIMEOUT_SECONDS", 0.2)
    chatbot.behaviour["handler"] = None

    async def hang(url, addresses, *a, **k):
        await asyncio.sleep(5)

    monkeypatch.setattr(chatclient, "pinned_post", hang)
    response = await client.post(f"/agents/{agent['id']}/chat-message", headers=auth, json=body)
    assert response.status_code == 502 and "didn't reply" in response.json()["error"]["message"]


async def test_chat_message_rate_limit(api, chatbot):
    client, headers, _, settings = api
    auth = headers()
    agent = await make_agent(client, auth, settings)
    body = {"messages": [{"role": "user", "content": "hi"}]}
    statuses = [
        (
            await client.post(f"/agents/{agent['id']}/chat-message", headers=auth, json=body)
        ).status_code
        for _ in range(21)
    ]
    assert statuses[:20] == [200] * 20 and statuses[20] == 429


async def work(settings, sessions, queue):
    for name in (queue, f"{queue}:analysis"):
        worker = Worker(
            **worker_options(settings, sessions, queue_name=name),
            burst=True,
            poll_delay=0.01,
            handle_signals=sys.platform == "win32",
        )
        try:
            await worker.async_run()
            assert worker.jobs_failed == 0
        finally:
            await worker.close()


async def start_run(
    client, auth, settings, sessions, agent, version=None, title="Correct the appointment"
):
    queue = client._transport.app.state.queue_name
    generated = await client.post(
        f"/agents/{agent['id']}/gauntlets:generate", headers=auth, json={}
    )
    await work(settings, sessions, queue)
    gauntlet = (await client.get(f"/gauntlets/{generated.json()['id']}", headers=auth)).json()
    assert gauntlet["generation_status"] == "ready"
    scenario = next(row for row in gauntlet["scenarios"] if title in row["title"])
    queued = await client.post(
        "/runs",
        headers=auth,
        json={
            "agent_version_id": (version or agent["latest_version"])["id"],
            "gauntlet_id": gauntlet["id"],
            "scenario_ids": [scenario["id"]],
            "max_call_duration_ms": 30_000,
            "budget_cents": 100,
            "confirm": True,
        },
    )
    assert queued.status_code == 200, queued.text
    return gauntlet, queued.json()


async def finished_call(client, auth, run):
    report = (await client.get(f"/runs/{run['id']}", headers=auth)).json()
    call = (await client.get(f"/calls/{report['calls'][0]['id']}", headers=auth)).json()
    return report, call


async def end_reason(sessions, call_id):
    async with sessions() as session:
        rows = (
            await session.scalars(
                select(m.CallEvent.payload).where(
                    m.CallEvent.call_id == call_id, m.CallEvent.type == "end"
                )
            )
        ).all()
    return rows[0]["data"]["reason"] if rows else None


@pytest.mark.parametrize("mode", ["simulated", "twilio"])
async def test_chat_run_to_verdict_without_credits(api, sessions, chatbot, mode):
    client, headers, _, settings = api
    settings.telephony_mode = mode
    auth = headers()
    agent = await make_agent(client, auth, settings, auth_header=KEY)
    gauntlet, queued = await start_run(client, auth, settings, sessions, agent)
    titles = [row["title"] for row in gauntlet["scenarios"]]
    assert not any("nterrupt" in title for title in titles)
    assert queued["channel"] == "chat" and queued["calls"][0]["channel"] == "chat"
    await work(settings, sessions, client._transport.app.state.queue_name)
    report, call = await finished_call(client, auth, queued)
    assert report["status"] == "done" and report["channel"] == "chat"
    assert call["status"] == "done" and call["verdict"] == "pass", call
    assert call["channel"] == "chat"
    assert call["turns"][0]["speaker"] == "heckler"
    assert call["audio"] is None
    assert call["metrics"]["latency_p50_ms"] is not None
    assert "sk-test-secret" not in json.dumps(call) + json.dumps(report)
    # Every request carried the key, and it is nowhere in what we stored.
    assert chatbot.seen and all(r.headers["authorization"] == KEY for r in chatbot.seen)
    async with sessions() as session:
        rows = (
            await session.execute(select(m.Call.scenario_snapshot, m.Call.twilio_call_sid))
        ).all()
        events = (await session.scalars(select(m.CallEvent.payload))).all()
        assert "sk-test-secret" not in json.dumps(
            [list(r) for r in rows] + list(events), default=str
        )
        assert rows[0].twilio_call_sid.startswith("chat_")
        setup = next(e for e in events if e.get("data", {}).get("channel") == "chat")
        assert setup["data"]["target"] == "chat" and setup["data"]["simulated"] is False
        assert rows[0].scenario_snapshot["channel"] == "chat"
        workspace_id = await session.scalar(
            select(m.Workspace.id).where(m.Workspace.scope_key == "org_alpha")
        )
        grant = await current_grant(session, workspace_id, "team")
        assert (await usage(session, grant))[0] == 0
        costs = (await session.scalars(select(m.CostLedger))).all()
        assert all(c.twilio_cost == 0 and c.twilio_minutes == 0 for c in costs)


async def test_chatbot_that_never_answers_is_a_connection_failure(api, sessions, chatbot):
    client, headers, _, settings = api
    auth = headers()
    agent = await make_agent(client, auth, settings)

    def down(request):
        raise httpx.ConnectError("refused")

    chatbot.behaviour["handler"] = down
    _, queued = await start_run(client, auth, settings, sessions, agent)
    await work(settings, sessions, client._transport.app.state.queue_name)
    report, call = await finished_call(client, auth, queued)
    assert call["status"] == "couldnt_connect" and call["verdict"] is None
    assert report["status"] == "done" and report["pass_rate"] is None
    # One try plus the one retry for a connection error.
    assert len(chatbot.seen) == 2
    assert call["audio"] is None and call["actual_cost_cents"] is not None


async def test_one_retry_for_a_server_error_then_the_conversation_continues(api, sessions, chatbot):
    client, headers, _, settings = api
    auth = headers()
    agent = await make_agent(client, auth, settings)
    attempts = []

    def flaky(request):
        attempts.append(request)
        return httpx.Response(503) if len(attempts) == 1 else None

    chatbot.behaviour["handler"] = flaky
    _, queued = await start_run(client, auth, settings, sessions, agent)
    await work(settings, sessions, client._transport.app.state.queue_name)
    _, call = await finished_call(client, auth, queued)
    assert call["status"] == "done" and call["verdict"] == "pass"
    assert len(attempts) > 2


async def test_chatbot_that_breaks_after_a_reply_is_judged_as_far_as_it_got(api, sessions, chatbot):
    client, headers, _, settings = api
    auth = headers()
    agent = await make_agent(client, auth, settings)
    attempts = []

    def breaks_after_first(request):
        attempts.append(request)
        return None if len(attempts) == 1 else httpx.Response(500, text="oops")

    chatbot.behaviour["handler"] = breaks_after_first
    _, queued = await start_run(client, auth, settings, sessions, agent)
    await work(settings, sessions, client._transport.app.state.queue_name)
    _, call = await finished_call(client, auth, queued)
    assert call["status"] == "done"
    assert call["verdict"] not in ("pass", "fail")
    assert [turn["speaker"] for turn in call["turns"]] == ["heckler", "agent", "heckler"]
    assert await end_reason(sessions, call["id"]) == "agent_error"
    # The first request, the second request and its single retry.
    assert len(attempts) == 3


async def test_test_call_sends_one_message(api, sessions, chatbot):
    client, headers, _, settings = api
    auth = headers()
    queue = client._transport.app.state.queue_name
    agent = await make_agent(client, auth, settings, auth_header=KEY)
    started = await client.post(
        f"/agents/{agent['id']}/test-call", headers=auth, json={"budget_cents": 30}
    )
    assert started.status_code == 202, started.text
    await work(settings, sessions, queue)
    assert len(chatbot.seen) == 1
    path = f"/agents/{agent['id']}/test-call/{started.json()['id']}"
    result = (await client.get(path, headers=auth)).json()
    assert result["answered"] is True and result["status"] == "done"

    chatbot.behaviour["handler"] = lambda request: httpx.Response(401)
    started = await client.post(
        f"/agents/{agent['id']}/test-call", headers=auth, json={"budget_cents": 30}
    )
    await work(settings, sessions, queue)
    path = f"/agents/{agent['id']}/test-call/{started.json()['id']}"
    result = (await client.get(path, headers=auth)).json()
    assert result["answered"] is False and result["status"] == "couldnt_connect"


async def test_cancel_stops_a_running_chat(api, sessions, chatbot):
    client, headers, _, settings = api
    auth = headers()
    agent = await make_agent(client, auth, settings)
    queue = client._transport.app.state.queue_name
    _, queued = await start_run(client, auth, settings, sessions, agent)
    waiting = asyncio.Event()
    never = asyncio.Event()

    async def stalls(request):
        waiting.set()
        await never.wait()

    chatbot.behaviour["handler"] = stalls
    processing = asyncio.create_task(work(settings, sessions, queue))
    await asyncio.wait_for(waiting.wait(), 10)
    cancelled = await client.post(f"/runs/{queued['id']}/cancel", headers=auth)
    assert cancelled.json()["status"] == "cancelled"
    await asyncio.wait_for(processing, 20)
    _, call = await finished_call(client, auth, queued)
    assert call["status"] == "cancelled"


async def test_locked_test_replays_on_a_chat_agent(api, sessions, chatbot):
    client, headers, _, settings = api
    auth = headers()
    queue = client._transport.app.state.queue_name
    agent = await make_agent(client, auth, settings, url=URL + "?bug=true")
    _, queued = await start_run(client, auth, settings, sessions, agent)
    await work(settings, sessions, queue)
    _, call = await finished_call(client, auth, queued)
    assert call["verdict"] == "fail", call
    finding = (await client.get("/findings", headers=auth)).json()["items"][0]
    locked = await client.post(f"/findings/{finding['id']}/lock", headers=auth)
    assert locked.status_code == 201, locked.text
    # The fix: a chatbot without the bug. Changing the URL clears the attestation.
    fixed = await client.patch(f"/agents/{agent['id']}", headers=auth, json={"chat": {"url": URL}})
    assert fixed.json()["authorisation"] is None
    await client.post(
        f"/agents/{agent['id']}/authorise", headers=auth, json={"kind": "owned", "attested": True}
    )
    newer = await client.post(f"/agents/{agent['id']}/versions", headers=auth, json={})
    verify = await client.post(
        f"/locked-tests/{locked.json()['id']}/verify",
        headers=auth,
        json={"agent_version_id": newer.json()["id"], "budget_cents": 100},
    )
    assert verify.status_code == 202, verify.text
    await work(settings, sessions, queue)
    result = (await client.get(f"/verifications/{verify.json()['id']}", headers=auth)).json()
    assert result["outcome"] == "fix_verified", result
    after = (await client.get(f"/calls/{result['after']['call_id']}", headers=auth)).json()
    assert after["channel"] == "chat"


async def test_url_change_between_queue_and_dial_is_not_dialled(api, sessions, chatbot):
    client, headers, _, settings = api
    auth = headers()
    agent = await make_agent(client, auth, settings)
    _, queued = await start_run(client, auth, settings, sessions, agent)
    await client.patch(
        f"/agents/{agent['id']}", headers=auth, json={"chat": {"url": "https://other.example/x"}}
    )
    await client.post(
        f"/agents/{agent['id']}/authorise", headers=auth, json={"kind": "owned", "attested": True}
    )
    await work(settings, sessions, client._transport.app.state.queue_name)
    _, call = await finished_call(client, auth, queued)
    assert call["status"] == "couldnt_connect" and chatbot.seen == []


async def test_channel_constraint_and_downgrade(sessions, isolated_db):
    config = Config(str(CONFIG_PATH))

    def downgrade(connection):
        config.attributes["connection"] = connection
        command.downgrade(config, "0013")

    async with sessions.begin() as session:
        workspace = m.Workspace(name="w")
        session.add(workspace)
        await session.flush()
        project = m.Project(workspace_id=workspace.id, name="p")
        session.add(project)
        await session.flush()
        repo = AgentRepository(session, workspace.id)
        await repo.add(
            project_id=project.id,
            name="c",
            description="d",
            channel="chat",
            chat_url=URL,
            chat_format="openai",
        )
    for bad in (
        {"channel": "voice", "phone_number": "+14155550142", "chat_url": URL},
        {"channel": "chat", "phone_number": "+14155550142", "chat_url": URL},
        {"channel": "chat", "chat_url": None},
        {"channel": "voice", "phone_number": None},
    ):
        with pytest.raises(IntegrityError):
            async with sessions.begin() as session:
                await AgentRepository(session, workspace.id).add(
                    project_id=project.id, name="x", description="d", **bad
                )
    with pytest.raises(RuntimeError, match="chat agent"):
        async with isolated_db.begin() as connection:
            await connection.run_sync(downgrade)
    async with sessions.begin() as session:
        await session.execute(text("DELETE FROM agents"))
    async with isolated_db.begin() as connection:
        await connection.run_sync(downgrade)
        columns = await connection.run_sync(
            lambda conn: {c["name"] for c in inspect(conn).get_columns("agents")}
        )
    assert "channel" not in columns and "chat_url" not in columns


async def test_chat_session_speaks_first_with_chat_wording_and_no_interruptions(chatbot):
    from datetime import UTC, datetime

    from heckle.api import schemas as s
    from heckle.llm import FakeLLMClient
    from heckle.telephony.chat import ChatTelephony
    from heckle.telephony.chatclient import ChatEndpoint
    from heckle.telephony.provider import DialCall

    systems = []

    class Recording(FakeLLMClient):
        async def stream(self, prompt, *, system=""):
            systems.append(system)
            yield "Yes, that works for me."

    settings = Settings(_env_file=None, environment="dev", llm_provider="fake")
    statuses, events = [], []

    async def callback(call, sid, status):
        statuses.append(status)

    async def sink(call_id, event):
        events.append(event)

    heckler = s.Heckler(
        id=f"hkl_{12:026d}",
        is_library=False,
        created_at=datetime.now(UTC),
        name="Chatty",
        attitude="Friendly",
        what_it_tests="Booking",
        traits=s.HecklerTraits(goal_style="booking", pace="steady", patience="high"),
        behaviour_rules=[s.BehaviourRule(instruction="Ask for an appointment.")],
        dials=s.HecklerDials(interruption_rate=10, patience=1),
        goal="Book a Tuesday cleaning",
        opening_line="Hi, I'd like a cleaning on Tuesday at 3 PM.",
    )
    provider = ChatTelephony(settings, Recording("NONE"), callback, sink)
    call = DialCall(
        "call_" + "1" * 26,
        "wsp_" + "1" * 26,
        "",
        20,
        heckler=heckler,
        chat=ChatEndpoint("http://chat.example/openai", "openai"),
    )
    sid = await provider.place_call(call)
    assert sid.startswith("chat_")
    await asyncio.wait_for(provider.sessions[sid], 20)
    assert statuses == ["initiated", "in-progress", "completed"]
    turns = [event.data for event in events if event.type == "turn"]
    assert turns and all(turn["start_ms"] == turn["end_ms"] for turn in turns)
    turns = [e.data for e in events if e.type == "turn"]
    assert turns[0]["speaker"] == "heckler"
    assert turns[0]["text"] == "Hi, I'd like a cleaning on Tuesday at 3 PM."
    assert turns[1]["speaker"] == "agent"
    assert not any(e.type == "interrupt_attempt" for e in events)
    setup = next(e.data for e in events if e.type == "setup")
    assert (setup["target"], setup["channel"], setup["simulated"]) == ("chat", "chat", False)
    assert systems and all("chatbot" in text and "voice" not in text.lower() for text in systems)
    assert "Hello" not in turns[0]["text"] and events[-1].type == "end"
