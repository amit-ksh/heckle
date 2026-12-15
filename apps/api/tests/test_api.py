import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from arq.worker import Worker
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions
from twilio.request_validator import RequestValidator

from heckle.api import fixtures
from heckle.api.auth import AmplifyAuthVerifier, find_member, plan_features, provision_workspace
from heckle.api.main import create_app
from heckle.core.config import Settings
from heckle.domain.demo import seed_demo
from heckle.domain.models import AuditLog, Call, CallEvent, Member, ReportCard, Workspace
from heckle.workers.worker import worker_options

TEST_ISSUER = "https://auth.example"
PLAN_PREFIXES = ("o:", "u:", "org:", "user:")


def claim_values(value):
    values = value if isinstance(value, list) else [value]
    found = []
    for item in values:
        if isinstance(item, str):
            for entry in item.split(","):
                entry = entry.strip()
                for prefix in PLAN_PREFIXES:
                    if entry.startswith(prefix):
                        found.append(entry.removeprefix(prefix))
    return found


@pytest.fixture
async def api(sessions):
    """An API client plus a ``headers()`` factory that mints Amplify-style ES256 tokens.

    ``headers(user, org, member_role=..., pla=..., fea=...)`` is a test convenience: a request hook
    makes sure the named workspace exists with the user as a member of that role (and plan),
    then swaps the hint for the real ``X-Heckle-Workspace`` header. ``org=None`` is the
    caller's personal workspace.
    """
    settings = Settings(
        _env_file=None,
        llm_provider="fake",
        telephony_mode="simulated",
        auth_issuer=TEST_ISSUER,
        public_base_url="https://api.example",
        public_web_url="https://web.example",
        twilio_auth_token="test-callback-secret",
        twilio_account_sid="AC" + "8" * 32,
    )
    key = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(key.public_key())) | {
        "kid": "local",
        "alg": "ES256",
    }
    key_requests = []

    def jwks(request):
        key_requests.append(str(request.url))
        return httpx.Response(200, json={"keys": [jwk]})

    roles = {"admin": "admin", "member": "tester", "tester": "tester", "viewer": "viewer"}

    def headers(user="user_alex", org="org_alpha", member_role="admin", o=None, **claims):
        now = datetime.now(UTC)
        pla, fea = claims.pop("pla", None), claims.pop("fea", None)
        if o is not None:
            org, member_role = o["id"], o["rol"]
        payload = {
            "iat": now,
            "sub": user,
            "email": f"{user}@example.test",
            "email_verified": True,
            "name": user.removeprefix("user_").title(),
            "role": "authenticated",
            "sid": "session",
            "exp": now + timedelta(minutes=5),
            "iss": settings.auth_issuer,
            "aud": settings.auth_issuer,
        } | claims
        result = {
            "Authorization": "Bearer "
            + jwt.encode(payload, key, algorithm="ES256", headers={"kid": "local"})
        }
        if org:
            result["X-Test-Org"] = org
            result["X-Test-Role"] = roles[member_role]
        plans = claim_values(pla)
        features = claim_values(fea)
        if plans or features:
            result["X-Test-Plan"] = (plans or ["-"])[0]
            result["X-Test-Features"] = ",".join(features) or "-"
        return result

    async def provision(request):
        org = request.headers.pop("x-test-org", None)
        role = request.headers.pop("x-test-role", "admin")
        plan = request.headers.pop("x-test-plan", None)
        features = request.headers.pop("x-test-features", None)
        if org is None and plan is None:
            return
        token = request.headers["authorization"].removeprefix("Bearer ")
        user = jwt.decode(token, options={"verify_signature": False})["sub"]
        async with sessions.begin() as session:
            if org is None:
                from heckle.api.auth import Identity, personal_workspace

                workspace, _ = await personal_workspace(session, Identity(user))
                workspace_id = workspace.id
            else:
                workspace_id = await provision_workspace(session, org, "Team workspace")
                member = await find_member(session, workspace_id, user)
                if member is None:
                    session.add(Member(workspace_id=workspace_id, user_id=user, role=role))
                else:
                    member.role, member.removed = role, False
                request.headers["X-Heckle-Workspace"] = workspace_id
            if plan is not None:
                workspace = await session.get(Workspace, workspace_id)
                workspace.plan = "free" if plan == "-" else plan
                listed = [] if features == "-" else features.split(",")
                workspace.billing_features = (
                    listed if features is not None else sorted(plan_features(workspace.plan))
                )
                workspace.billing_observed_at = 1

    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.MockTransport(jwks)) as auth_http,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=settings.public_base_url,
            event_hooks={"request": [provision]},
        ) as client,
    ):
        app.state.sessions = sessions
        app.state.auth = AmplifyAuthVerifier(settings, auth_http)
        try:
            yield client, headers, key_requests, settings
        finally:
            for pattern in (f"{settings.redis_key_prefix}*", f"arq:*:{settings.redis_key_prefix}*"):
                keys = [key async for key in app.state.redis.scan_iter(match=pattern)]
                if keys:
                    await app.state.redis.delete(*keys)


async def test_amplify_token_provisions_personal_workspace_once(api, sessions):
    client, headers, key_requests, _ = api
    assert (await client.get("/agents")).json()["error"]["code"] == "unauthenticated"
    expired = datetime.now(UTC) - timedelta(minutes=1)
    assert (await client.get("/agents", headers=headers(exp=expired))).status_code == 401
    skewed = datetime.now(UTC) + timedelta(seconds=2)
    assert (await client.get("/agents", headers=headers(iat=skewed))).status_code == 200
    future = datetime.now(UTC) + timedelta(minutes=2)
    assert (await client.get("/agents", headers=headers(iat=future))).status_code == 401
    # No nbf claim is required, and the standard claims are.
    for bad in (
        {"role": "anon"},
        {"iss": "https://elsewhere.example"},
        {"aud": "https://elsewhere.example"},
    ):
        assert (await client.get("/agents", headers=headers(org=None, **bad))).status_code == 401
    for response in await asyncio.gather(
        *(client.get("/agents", headers=headers(org=None)) for _ in range(4))
    ):
        assert response.status_code == 200
    agent = (
        await client.post(
            "/agents",
            headers=headers(org=None),
            json={
                "name": "Support line",
                "description": "Helps customers",
                "phone_number": "(415) 555-0142",
            },
        )
    ).json()
    assert agent["phone_number"] == "+14155550142"
    assert agent["latest_version"]["label"] == "v1"
    assert len(key_requests) == 1 and key_requests[0] == f"{TEST_ISSUER}/auth/jwks"

    agent_path = f"/agents/{agent['id']}"
    other = headers(user="user_sam", org=None)
    assert (await client.get(agent_path, headers=other)).status_code == 404
    team = headers(org="org_beta")
    assert (await client.get(agent_path, headers=team)).status_code == 404
    assert (await client.get(agent_path, headers=headers(org=None))).json() == agent

    async with sessions() as session:
        personal = await session.scalar(
            select(Workspace).where(Workspace.scope_key == "personal:user_alex")
        )
        assert personal.personal and personal.name == "Personal workspace"
        members = await session.scalars(select(Member).where(Member.workspace_id == personal.id))
        assert [(member.user_id, member.role) for member in members] == [("user_alex", "admin")]


async def run_analysis_worker(client, sessions):
    app = client._transport.app
    worker = Worker(
        **worker_options(
            app.state.settings, sessions, queue_name=f"{app.state.queue_name}:analysis"
        ),
        burst=True,
        poll_delay=0.01,
        handle_signals=sys.platform == "win32",
    )
    try:
        await worker.async_run()
    finally:
        await worker.close()


async def test_run_estimate_confirmation_admission_and_pagination(api, sessions):
    client, headers, _, _ = api
    auth = headers()
    blocked = await client.post(
        "/agents",
        headers=auth,
        json={
            "name": "Blocked",
            "description": "Blocked destination",
            "phone_number": "+1 900 555 1234",
        },
    )
    assert blocked.json()["error"]["code"] == "blocked_number"
    agent = (
        await client.post(
            "/agents",
            headers=auth,
            json={
                "name": "Support line",
                "description": "Helps customers",
                "phone_number": "+14155550142",
            },
        )
    ).json()
    agent_id = agent["id"]
    gauntlet = await client.post(f"/agents/{agent_id}/gauntlets:generate", headers=auth, json={})
    assert gauntlet.status_code == 201, gauntlet.text

    await run_analysis_worker(client, sessions)
    gauntlet_id = gauntlet.json()["id"]
    generated = await client.get(f"/gauntlets/{gauntlet_id}", headers=auth)
    assert len(generated.json()["scenarios"]) == 5
    target = {
        "agent_version_id": agent["latest_version"]["id"],
        "gauntlet_id": gauntlet.json()["id"],
        "budget_cents": 200,
        "max_call_duration_ms": 60_000,
    }
    estimate = (await client.post("/runs", headers=auth, json=target)).json()
    assert estimate == {
        "kind": "estimate",
        "call_count": 5,
        "estimated_duration_ms": 300_000,
        "estimated_cost_cents": 125,
        "budget_cents": 200,
    }
    assert not (await client.get("/runs", headers=auth)).json()["items"]
    assert (await client.post("/runs", headers=auth, json=target | {"confirm": True})).json()[
        "error"
    ]["code"] == "not_authorised_number"
    grant = await client.post(
        f"/agents/{agent_id}/authorise",
        headers=auth,
        json={
            "kind": "permission",
            "attested": True,
            "evidence": "Test permission",
        },
    )
    assert grant.status_code == 200, grant.text
    assert grant.json()["authorisation"]["kind"] == "permission"
    assert (
        await client.post(
            "/runs", headers=auth, json=target | {"confirm": True, "budget_cents": 124}
        )
    ).json()["error"]["code"] == "budget_exceeded"
    starts = await asyncio.gather(
        *(client.post("/runs", headers=auth, json=target | {"confirm": True}) for _ in range(2))
    )
    assert sorted(reply.status_code for reply in starts) == [200, 429]
    run = next(reply.json() for reply in starts if reply.status_code == 200)
    refused = next(reply.json() for reply in starts if reply.status_code == 429)
    assert refused["error"]["details"]["reason"] == "concurrency_limit"
    assert run["kind"] == "run" and run["status"] == "queued" and len(run["calls"]) == 5
    assert (
        await client.get(f"/runs/{run['id']}", headers=headers(org="org_beta"))
    ).status_code == 404

    first = (await client.get("/runs?limit=1", headers=auth)).json()
    assert first["items"][0]["id"] == run["id"]
    assert first["next_cursor"] is None

    private = (await client.post(f"/runs/{run['id']}/report-card", headers=auth, json={})).json()
    assert private["visibility"] == "private" and private["share_token"] is None
    public = (
        await client.post(
            f"/runs/{run['id']}/report-card", headers=auth, json={"visibility": "public"}
        )
    ).json()
    assert (await client.get(public["share_url"])).json()["id"] == public["id"]
    await client.post(
        f"/runs/{run['id']}/report-card", headers=auth, json={"visibility": "private"}
    )
    assert (await client.get(public["share_url"])).status_code == 404

    cancelled = (await client.post(f"/runs/{run['id']}/cancel", headers=auth)).json()
    assert cancelled["status"] == "cancelled"
    assert {call["status"] for call in cancelled["calls"]} == {"cancelled"}
    changed = await client.patch(
        f"/agents/{agent_id}", headers=auth, json={"phone_number": "+14155550143"}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["phone_number"] == "+14155550143"
    assert changed.json()["authorisation"] is None
    assert (
        await client.post(f"/agents/{agent_id}/test-call", headers=auth, json={"budget_cents": 30})
    ).status_code == 403

    async with sessions() as session:
        assert (
            await session.scalar(select(AuditLog).where(AuditLog.target == agent_id))
        ).action == "agent.authorised"


@pytest.fixture
def scenario_body():
    return fixtures.SCENARIOS[0].model_dump(mode="json", exclude={"id", "gauntlet_id"})


async def test_scenario_create_update_and_delete(api, scenario_body):
    client, headers, _, _ = api
    auth = headers()
    agent = await client.post(
        "/agents",
        headers=auth,
        json={
            "name": "Support line",
            "description": "Helps customers",
            "phone_number": "+14155550142",
        },
    )
    assert agent.status_code == 201, agent.text
    gauntlet = await client.post(
        f"/agents/{agent.json()['id']}/gauntlets:generate", headers=auth, json={}
    )
    assert gauntlet.status_code == 201, gauntlet.text
    gauntlet_id = gauntlet.json()["id"]
    gauntlet_path = f"/gauntlets/{gauntlet_id}"
    create_path = f"{gauntlet_path}/scenarios"
    other_org = await client.post(create_path, headers=headers(org="org_beta"), json=scenario_body)
    assert other_org.status_code == 404
    created = await client.post(create_path, headers=auth, json=scenario_body)
    assert created.status_code == 201, created.text
    scenario = created.json()
    assert scenario["gauntlet_id"] == gauntlet_id
    assert scenario["title"] == scenario_body["title"]

    scenario_path = f"/scenarios/{scenario['id']}"
    updated = await client.patch(scenario_path, headers=auth, json={"title": "Updated scenario"})
    assert updated.status_code == 200, updated.text
    assert updated.json() == scenario | {"title": "Updated scenario"}
    deleted = await client.delete(scenario_path, headers=auth)
    assert deleted.status_code == 204, deleted.text
    detail = await client.get(gauntlet_path, headers=auth)
    assert detail.status_code == 200, detail.text
    assert scenario["id"] not in {item["id"] for item in detail.json()["scenarios"]}


async def test_canvas_receipts_and_sse(api, sessions):
    client, headers, _, _ = api
    auth = headers()
    empty = await client.get("/runs", headers=auth)
    assert empty.json()["items"] == []
    async with sessions.begin() as session:
        workspace = await session.scalar(
            select(Workspace).where(Workspace.scope_key == "org_alpha")
        )
        await seed_demo(session, workspace.id)
        await seed_demo(session, workspace.id)
        report = await session.scalar(
            select(ReportCard).where(ReportCard.workspace_id == workspace.id)
        )
    response = await client.get(f"/runs/{report.run_id}", headers=auth)
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["agent_name"] == "Clinic booking line"
    assert {call["verdict"] for call in run["calls"]} == {"fail", "pass", None}
    assert any(call["status"] == "no_answer" for call in run["calls"])
    call_id = next(call["id"] for call in run["calls"] if call["verdict"] == "fail")
    call = (await client.get(f"/calls/{call_id}", headers=auth)).json()
    assert all(claim["receipt"]["validated"] for claim in call["claims"])
    assert {91_000, 96_000, 102_000, 111_000} <= {turn["start_ms"] for turn in call["turns"]}
    events = await client.get(f"/runs/{run['id']}/events", headers=auth)
    assert events.headers["content-type"].startswith("text/event-stream")
    frames = [
        json.loads(line[6:]) for line in events.text.splitlines() if line.startswith("data: ")
    ]
    assert frames[-1]["type"] == "run.done"
    assert (await client.get(f"/r/{report.share_token}")).json()["pass_rate"] == 2 / 3
    assert (
        await client.get(f"/runs/{run['id']}", headers=headers(org="org_beta"))
    ).status_code == 404


async def test_twilio_callbacks_are_signed_scoped_and_idempotent(api, sessions):
    client, headers, _, settings = api
    auth = headers()
    agent = (
        await client.post(
            "/agents",
            headers=auth,
            json={
                "name": "Support line",
                "description": "Helps customers",
                "phone_number": "+14155550142",
            },
        )
    ).json()
    await client.post(
        f"/agents/{agent['id']}/authorise", headers=auth, json={"kind": "owned", "attested": True}
    )
    queued = await client.post(
        f"/agents/{agent['id']}/test-call", headers=auth, json={"budget_cents": 30}
    )
    assert queued.status_code == 202, queued.text
    call_id = queued.json()["id"]
    check_path = f"/agents/{agent['id']}/test-call/{call_id}"
    pending = (await client.get(check_path, headers=auth)).json()
    assert pending["status"] == "queued" and pending["answered"] is None
    call_sid = "CA" + "a" * 32
    async with sessions.begin() as session:
        row = await session.scalar(select(Call).where(Call.id == call_id))
        row.twilio_call_sid = call_sid
        workspace_id = row.workspace_id
    data = {
        "CallSid": call_sid,
        "CallStatus": "no-answer",
        "AccountSid": settings.twilio_account_sid,
    }
    path = f"/twilio/status?workspace_id={workspace_id}"
    rejected = await client.post(path, data=data)
    assert rejected.status_code == 403, rejected.text
    signed = RequestValidator(settings.twilio_auth_token.get_secret_value()).compute_signature(
        settings.public_base_url + path, data
    )
    for _ in range(2):
        accepted = await client.post(path, data=data, headers={"X-Twilio-Signature": signed})
        assert accepted.status_code == 200, accepted.text
    call = (await client.get(f"/calls/{call_id}", headers=auth)).json()
    assert call["status"] == "no_answer" and call["verdict"] is None
    completed = (await client.get(check_path, headers=auth)).json()
    assert completed["status"] == "no_answer" and completed["answered"] is False
    async with sessions() as session:
        events = await session.scalars(
            select(CallEvent).where(
                CallEvent.workspace_id == workspace_id, CallEvent.call_id == call_id
            )
        )
        assert [event.type for event in events] == ["twilio.status.no-answer"]


async def test_a_mismatched_receipt_makes_a_verdict_inconclusive(api, sessions):
    from heckle.core.ids import new_id
    from heckle.domain.models import Timeline, Verdict

    client, headers, _, settings = api
    await client.get("/agents", headers=headers())
    async with sessions.begin() as session:
        workspace = await session.scalar(
            select(Workspace).where(Workspace.scope_key == "org_alpha")
        )
        workspace_id = workspace.id
    agent = (
        await client.post(
            "/agents",
            headers=headers(),
            json={
                "name": "Support line",
                "description": "Helps customers",
                "phone_number": "+14155550142",
            },
        )
    ).json()
    await client.post(
        f"/agents/{agent['id']}/authorise",
        headers=headers(),
        json={
            "kind": "permission",
            "attested": True,
        },
    )
    queued = await client.post(
        f"/agents/{agent['id']}/test-call", headers=headers(), json={"budget_cents": 30}
    )
    call_id = queued.json()["id"]
    turn_id = new_id("trn")
    async with sessions.begin() as session:
        call = await session.scalar(
            select(Call).where(Call.workspace_id == workspace_id, Call.id == call_id)
        )
        call.status = "done"
        session.add(
            Timeline(
                workspace_id=workspace_id,
                call_id=call_id,
                turns=[
                    {
                        "id": turn_id,
                        "speaker": "agent",
                        "text": "Tuesday at 4 PM.",
                        "start_ms": 1000,
                        "end_ms": 2000,
                    }
                ],
                metrics={},
                truth_ledger=[],
            )
        )
        for dimension, quote, offset in (
            ("claim_truth", "Tuesday at 3 PM.", 1000),
            ("task_outcome", "Tuesday at 4 PM.", 999),
        ):
            session.add(
                Verdict(
                    workspace_id=workspace_id,
                    call_id=call_id,
                    dimension=dimension,
                    outcome="fail",
                    explanation="A failing verdict",
                    judge_version="v1",
                    judge_model=settings.llm_smart_model,
                    validated=True,
                    receipt={
                        "evidence": [{"turn_id": turn_id, "quote": quote, "offset_ms": offset}]
                    },
                )
            )
    response = await client.get(f"/calls/{call_id}", headers=headers())
    assert response.status_code == 200, response.text
    assert response.json()["verdict"] == "inconclusive"
    for verdict in response.json()["verdicts"]:
        assert verdict["outcome"] == "inconclusive" and not verdict["receipt"]["validated"]
