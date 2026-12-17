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
from sqlalchemy import select, text
from test_api import api as api
from test_data_model import CONFIG_PATH
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.core import outbound
from heckle.core.config import Settings
from heckle.core.secrets import decrypt_secret
from heckle.domain import models as m
from heckle.domain.credits import current_grant, usage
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
            return behaviour["handler"](request)
        transport = httpx.ASGITransport(app=fake_chatbot.app)
        async with httpx.AsyncClient(transport=transport, base_url="https://chat.example") as c:
            return await c.request(
                request.method, request.url.path, content=request.content, headers=request.headers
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


@pytest.mark.parametrize("mode", ["simulated", "twilio"])
async def test_chat_run_to_verdict_without_credits(api, sessions, chatbot, mode):
    client, headers, _, settings = api
    settings.telephony_mode = mode
    auth = headers()
    agent = await make_agent(client, auth, settings, auth_header=KEY)
    app = client._transport.app
    queue = app.state.queue_name

    async def work():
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

    generated = await client.post(
        f"/agents/{agent['id']}/gauntlets:generate", headers=auth, json={}
    )
    await work()
    gauntlet = (await client.get(f"/gauntlets/{generated.json()['id']}", headers=auth)).json()
    assert gauntlet["generation_status"] == "ready"
    titles = [row["title"] for row in gauntlet["scenarios"]]
    assert not any("nterrupt" in title for title in titles)
    mind_changer = next(
        row for row in gauntlet["scenarios"] if "Correct the appointment" in row["title"]
    )
    queued = await client.post(
        "/runs",
        headers=auth,
        json={
            "agent_version_id": agent["latest_version"]["id"],
            "gauntlet_id": gauntlet["id"],
            "scenario_ids": [mind_changer["id"]],
            "max_call_duration_ms": 30_000,
            "budget_cents": 100,
            "confirm": True,
        },
    )
    assert queued.status_code == 200, queued.text
    assert queued.json()["channel"] == "chat" and queued.json()["calls"][0]["channel"] == "chat"
    await work()
    report = (await client.get(f"/runs/{queued.json()['id']}", headers=auth)).json()
    assert report["status"] == "done" and report["channel"] == "chat"
    call = (await client.get(f"/calls/{report['calls'][0]['id']}", headers=auth)).json()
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
