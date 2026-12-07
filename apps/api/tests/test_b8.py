from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from test_api import api as api
from test_api import run_analysis_worker
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.domain import models as m
from heckle.domain.demo import seed_demo
from heckle.domain.repo import WorkspaceScopedRepository
from heckle.judge.metrics import percentile
from heckle.llm import FakeLLMClient
from heckle.workers.generation import regenerate
from heckle.workers.queue import job_key


@pytest.fixture
async def demo_api(api, sessions):
    client, headers, _, _ = api
    auth = headers()
    await client.get("/agents", headers=auth)
    async with sessions.begin() as session:
        workspace_id = await session.scalar(
            select(m.Workspace.id).where(m.Workspace.clerk_org_id == "org_alpha")
        )
        await seed_demo(session, workspace_id)
    agent = (await client.get("/agents", headers=auth)).json()["items"][0]
    return client, headers, agent, workspace_id


async def test_list_gauntlets_filters_and_pages(demo_api, sessions):
    client, headers, agent, workspace_id = demo_api
    auth = headers()
    await client.post(
        f"/agents/{agent['id']}/authorise", headers=auth, json={"kind": "owned", "attested": True}
    )
    test_call = await client.post(
        f"/agents/{agent['id']}/test-call", headers=auth, json={"budget_cents": 30}
    )
    assert test_call.status_code == 202
    async with sessions.begin() as session:
        repo = WorkspaceScopedRepository(session, workspace_id, m.Gauntlet)
        await repo.add(agent_id=agent["id"], name="Connection check")
    path = f"/gauntlets?agent_id={agent['id']}&limit=1"
    response = await client.get(path, headers=headers())
    assert response.status_code == 200
    first = response.json()
    second = (await client.get(f"{path}&cursor={first['next_cursor']}", headers=headers())).json()
    third = (await client.get(f"{path}&cursor={second['next_cursor']}", headers=auth)).json()
    assert {page["items"][0]["name"] for page in (first, second, third)} == {
        "Booking basics",
        "Connection check",
        "Security basics",
    }
    assert third["next_cursor"] is None
    assert (await client.get(path, headers=headers(org="org_beta"))).status_code == 404


async def test_list_agent_versions_is_scoped(demo_api):
    client, headers, agent, _ = demo_api
    path = f"/agents/{agent['id']}/versions"
    response = await client.get(path, headers=headers())
    assert response.status_code == 200
    assert [version["label"] for version in response.json()["items"]] == ["v3", "v2"]
    page = (await client.get(path, headers=headers(), params={"limit": 1})).json()
    assert [version["label"] for version in page["items"]] == ["v3"]
    next_page = (
        await client.get(
            path, headers=headers(), params={"limit": 1, "cursor": page["next_cursor"]}
        )
    ).json()
    assert [version["label"] for version in next_page["items"]] == ["v2"]
    assert next_page["next_cursor"] is None
    assert (await client.get(path, headers=headers(org="org_beta"))).status_code == 404


async def test_list_locked_tests_includes_latest_verification(demo_api, sessions):
    client, headers, agent, workspace_id = demo_api
    path = f"/locked-tests?agent_id={agent['id']}"
    response = await client.get(path, headers=headers())
    assert response.status_code == 200
    locked = response.json()["items"][0]
    latest = locked["latest_verification"]
    assert latest["locked_test_id"] == locked["id"]
    assert latest["outcome"] == "fix_verified"
    async with sessions.begin() as session:
        previous = await session.get(m.Verification, latest["id"])
        newer = m.Verification(
            workspace_id=workspace_id,
            locked_test_id=locked["id"],
            before_call_id=previous.before_call_id,
            after_call_id=previous.after_call_id,
            created_at=previous.created_at + timedelta(minutes=1),
        )
        session.add(newer)
        await session.flush()
        new_id = newer.id
    latest = (await client.get(path, headers=headers())).json()["items"][0]["latest_verification"]
    assert latest["id"] == new_id
    assert latest["outcome"] is None
    assert (await client.get(path, headers=headers(org="org_beta"))).status_code == 404


async def test_regenerate_scenario_updates_only_the_target(demo_api, sessions):

    client, headers, agent, workspace_id = demo_api
    auth = headers()
    listed = await client.get(f"/gauntlets?agent_id={agent['id']}", headers=auth)
    gauntlet = next(row for row in listed.json()["items"] if row["name"] == "Booking basics")
    original = gauntlet["scenarios"][0]
    async with sessions() as session:
        row = await WorkspaceScopedRepository(session, workspace_id, m.Scenario).get(original["id"])
        revision = row.updated_at
    path = f"/scenarios/{original['id']}/regenerate"
    response = await client.post(path, headers=auth)
    assert response.status_code == 202
    queued = response.json()
    assert queued["status"] == "queued" and queued["scenario"] is None
    poll = f"{path}/{queued['job_id']}"
    assert (await client.get(poll, headers=headers(org="org_beta"))).status_code == 404
    assert (await client.get(poll, headers=auth)).json()["status"] == "queued"
    await run_analysis_worker(client, sessions)
    ready = (await client.get(poll, headers=auth)).json()
    assert ready["status"] == "ready"
    scenario = ready["scenario"]
    assert scenario["id"] == original["id"]
    assert scenario["gauntlet_id"] == gauntlet["id"]
    assert scenario != original
    updated = (await client.get(f"/gauntlets/{gauntlet['id']}", headers=auth)).json()["scenarios"]
    assert updated == [scenario, *gauntlet["scenarios"][1:]]
    replay = await regenerate(
        {
            "sessions": sessions,
            "job_id": job_key(
                "regenerate",
                workspace_id,
                original["id"],
                queued["job_id"],
                queue=client._transport.app.state.queue_name,
            ),
            "job_try": 2,
            "llm": FakeLLMClient(""),
        },
        workspace_id,
        original["id"],
        revision,
    )
    assert replay == scenario


async def test_regeneration_keeps_edits_made_while_waiting(demo_api, sessions):
    client, headers, agent, _ = demo_api
    auth = headers()
    result = await client.get(f"/gauntlets?agent_id={agent['id']}", headers=auth)
    booking = next(row for row in result.json()["items"] if row["name"] == "Booking basics")
    scenario_id = booking["scenarios"][0]["id"]
    path = f"/scenarios/{scenario_id}"
    job = (await client.post(f"{path}/regenerate", headers=auth)).json()
    edited = await client.patch(path, headers=auth, json={"title": "Edited scenario"})
    assert edited.status_code == 200
    await run_analysis_worker(client, sessions)
    result = await client.get(f"{path}/regenerate/{job['job_id']}", headers=auth)
    assert result.json() == {
        "job_id": job["job_id"],
        "status": "failed",
        "scenario": None,
        "generation_error": "The scenario changed or is no longer available.",
    }


def test_p95_uses_the_nearest_rank_instead_of_the_maximum():
    assert percentile(list(range(20, 0, -1)), 0.95) == 19


async def test_run_aggregates_and_agent_last_run_use_judged_calls(demo_api):
    client, headers, agent, _ = demo_api
    auth = headers()
    runs = (await client.get("/runs", headers=auth)).json()["items"]
    run = next(run for run in runs if run["gauntlet_id"])
    expected = {
        "agent_id": agent["id"],
        "pass_rate": 2 / 3,
        "contradicted_count": 1,
        "verdict_counts": {"pass": 2, "fail": 1, "inconclusive": 0},
        "fixes_verified_count": 0,
        "latency_p50_ms": 1000,
        "latency_p95_ms": 3000,
    }
    detail = (await client.get(f"/runs/{run['id']}", headers=auth)).json()
    for field, value in expected.items():
        assert run[field] == detail[field] == value, field
    latest = next(run for run in runs if run["id"] == agent["last_run"]["id"])
    assert latest["fixes_verified_count"] == 1
    assert agent["last_run"] == {
        "id": latest["id"],
        "status": "done",
        "pass_rate": 1.0,
        "started_at": latest["created_at"],
    }


async def test_call_latency_by_speaker_and_absent_simulated_audio(demo_api):
    client, headers, _, _ = demo_api
    auth = headers()
    finding = (await client.get("/findings", headers=auth)).json()["items"][0]
    call = (await client.get(f"/calls/{finding['call_id']}", headers=auth)).json()
    assert finding["run_id"] == call["run_id"]
    assert call["audio"] is None
    assert (
        call["metrics"]
        | {
            "latency_p50_ms": 2500,
            "latency_p95_ms": 3000,
            "agent_latency_p50_ms": 2500,
            "agent_latency_p95_ms": 3000,
            "heckler_latency_p50_ms": 1000,
            "heckler_latency_p95_ms": 1000,
        }
        == call["metrics"]
    )


async def test_workspace_stats_excludes_old_and_foreign_data(demo_api, sessions):
    client, headers, _, workspace_id = demo_api
    auth = headers()
    path = "/workspace/stats?range=7d"
    assert (await client.get(path, headers=auth)).json() == {
        "fixes_verified": 1,
        "runs": 3,
        "calls": 7,
        "contradicted": 2,
    }
    assert (await client.get(path, headers=headers(org="org_beta"))).json() == {
        "fixes_verified": 0,
        "runs": 0,
        "calls": 0,
        "contradicted": 0,
    }
    old = datetime.now(UTC) - timedelta(days=8)
    async with sessions.begin() as session:
        for model in (m.Run, m.Call, m.Verification):
            await session.execute(
                update(model).where(model.workspace_id == workspace_id).values(created_at=old)
            )
        await session.execute(
            update(m.Call).where(m.Call.workspace_id == workspace_id).values(ended_at=old)
        )
    assert (await client.get(path, headers=auth)).json() == {
        "fixes_verified": 0,
        "runs": 0,
        "calls": 0,
        "contradicted": 0,
    }


async def test_repeat_multiplies_scenarios_and_estimate(demo_api, sessions):
    client, headers, agent, workspace_id = demo_api
    auth = headers()
    runs = (await client.get("/runs", headers=auth)).json()["items"]
    gauntlet_id = next(run["gauntlet_id"] for run in runs if run["gauntlet_id"])
    await client.post(
        f"/agents/{agent['id']}/authorise", headers=auth, json={"kind": "owned", "attested": True}
    )
    async with sessions.begin() as session:
        workspace = await session.get(m.Workspace, workspace_id)
        workspace.limits = {"concurrent_calls": 10}
    body = {
        "agent_version_id": agent["latest_version"]["id"],
        "gauntlet_id": gauntlet_id,
        "budget_cents": 200,
        "max_call_duration_ms": 60_000,
    }
    for repeat in (0, 6, True):
        response = await client.post("/runs", headers=auth, json=body | {"repeat": repeat})
        assert response.status_code == 422
    estimate = (await client.post("/runs", headers=auth, json=body | {"repeat": 2})).json()
    assert estimate["call_count"] == 10
    assert estimate["estimated_duration_ms"] == 600_000
    assert estimate["estimated_cost_cents"] == 250
    refused = await client.post("/runs", headers=auth, json=body | {"repeat": 2, "confirm": True})
    assert refused.json()["error"]["code"] == "budget_exceeded"
    submitted = await client.post(
        "/runs", headers=auth, json=body | {"repeat": 2, "confirm": True, "budget_cents": 250}
    )
    assert submitted.status_code == 200, submitted.text
    calls = submitted.json()["calls"]
    assert len({call["id"] for call in calls}) == 10
    gauntlet = (await client.get(f"/gauntlets/{gauntlet_id}", headers=auth)).json()
    assert sorted(call["scenario_id"] for call in calls) == sorted(
        scenario["id"] for scenario in gauntlet["scenarios"] * 2
    )


@pytest.mark.parametrize("legacy_callback", [False, True])
async def test_completed_recording_is_stored_once_and_signed(
    demo_api, sessions, monkeypatch, legacy_callback
):
    import boto3
    from botocore.config import Config
    from pydantic import SecretStr
    from twilio.request_validator import RequestValidator

    from heckle.telephony.provider import TwilioTelephony

    client, headers, _, workspace_id = demo_api
    auth = headers()
    app = client._transport.app
    settings = app.state.settings
    settings.telephony_mode = "simulated" if legacy_callback else "twilio"
    settings.r2_endpoint = "https://recordings.example"
    settings.r2_access_key_id = SecretStr("test-key")
    settings.r2_secret_access_key = SecretStr("test-secret")
    storage = boto3.client(
        "s3",
        endpoint_url=settings.r2_endpoint,
        region_name="auto",
        config=Config(signature_version="s3v4"),
        aws_access_key_id="test-key",
        aws_secret_access_key="test-secret",
    )
    stored = []
    downloaded = []

    def store(**object_fields):
        stored.append(object_fields)

    async def download(self, recording_sid):
        downloaded.append(recording_sid)
        return b"dual channel recording"

    monkeypatch.setattr(storage, "put_object", store)
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: storage)
    monkeypatch.setattr(TwilioTelephony, "download_recording", download)
    finding = (await client.get("/findings", headers=auth)).json()["items"][0]
    call_id = finding["call_id"]
    path = f"/twilio/recording?workspace_id={workspace_id}&call_id={call_id}"
    data = {
        "CallSid": "CA" + "a" * 32,
        "AccountSid": settings.twilio_account_sid,
        "RecordingSid": "RE" + "b" * 32,
        "RecordingStatus": "completed",
    }
    signature = RequestValidator(settings.twilio_auth_token.get_secret_value()).compute_signature(
        settings.public_base_url + path, data
    )
    for _ in range(2):
        response = await client.post(path, headers={"X-Twilio-Signature": signature}, data=data)
        assert response.status_code == 200, response.text
    call_path = f"/calls/{call_id}"
    if legacy_callback:
        settings.telephony_mode = "twilio"
        pending = await client.get(call_path, headers=auth)
        assert pending.json()["audio"] is None
    await run_analysis_worker(client, sessions)
    audio = (await client.get(call_path, headers=auth)).json()["audio"]
    assert audio["channels"] == ["agent", "heckler"]
    assert audio["url"].startswith(settings.r2_endpoint + "/")
    assert "X-Amz-Signature=" in audio["url"] and "X-Amz-Expires=300" in audio["url"]
    assert (
        datetime.now(UTC)
        < datetime.fromisoformat(audio["expires_at"])
        <= (datetime.now(UTC) + timedelta(minutes=5))
    )
    assert downloaded == [data["RecordingSid"]]
    assert stored == [
        {
            "Bucket": settings.r2_bucket,
            "Key": f"recordings/{workspace_id}/{call_id}.wav",
            "Body": b"dual channel recording",
            "ContentType": "audio/wav",
        }
    ]
    assert (await client.get(call_path, headers=headers(org="org_beta"))).status_code == 404
