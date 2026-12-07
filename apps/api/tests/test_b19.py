import json
import shutil
import subprocess
import sys
import wave
from array import array
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from arq.worker import Worker
from pydantic import SecretStr
from sqlalchemy import select
from test_api import api as api
from test_data_model import create_call
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.api import imports
from heckle.core.ids import new_id
from heckle.domain import models as m
from heckle.domain.repo import CallRepository, WorkspaceScopedRepository
from heckle.evidence.pii import luhn, regex_values, replace_values
from heckle.gateway.events import Event
from heckle.judge.analysis import ClaimChecks, ClaimLedger, DimensionVerdicts, Summary
from heckle.llm import FakeLLMClient
from heckle.llm.usage import llm_request
from heckle.storage import local_audio_path, put_audio
from heckle.workers import worker as arq_worker
from heckle.workers.queue import job_key
from heckle.workers.retention import purge_retention

PHONE = "+1 (415) 555-0123"
EMAIL = "customer@example.test"
CARD = "4111 1111 1111 1111"
SSN = "555-55-1234"
DOB = "01/23/1989"
STREET = "42 Main Street"
NAME = "Jordan Sample"
REGEX_VALUES = (PHONE, EMAIL, CARD, SSN, DOB, STREET, NAME)
PRIVATE_INTRO = (
    f"My name is {NAME}, my phone is {PHONE}, my email is {EMAIL}, my card is {CARD}, "
    f"my SSN is {SSN}, DOB: {DOB}, and I live at {STREET}."
)


def test_parse_and_regex_redaction():
    turns = imports.parse_transcript(
        f"Caller: {PRIVATE_INTRO}\n\nAgent: I found order number 4111111111111111 at 3:40 PM."
    )
    assert [turn.speaker for turn in turns] == ["caller", "agent"]
    values = regex_values(turn.text for turn in turns)
    assert set(values) == {*REGEX_VALUES, "Jordan", "Sample"}
    assert set(values.values()) == {
        "[PHONE]",
        "[EMAIL]",
        "[CARD]",
        "[SSN]",
        "[DOB]",
        "[ADDRESS]",
        "[NAME]",
    }
    assert "3:40 PM" in replace_values(turns[1].text, values)
    assert "4111111111111111" in replace_values(turns[1].text, values)
    assert luhn(CARD)
    assert not luhn("4111 1111 1111 1112")
    assert not regex_values(["Card 4111 1111 1111 1112 or order 4155550123"])
    with pytest.raises(imports.ApiError):
        imports.parse_transcript("Caller: Hi.\nUnknown: Hello.")
    with pytest.raises(imports.ApiError):
        imports.parse_transcript(
            [
                {"speaker": "agent", "text": "Hi", "start_ms": 9},
                {"speaker": "caller", "text": "Hello", "start_ms": 2},
            ]
        )


def mono_audio():
    output = BytesIO()
    with wave.open(output, "wb") as file:
        file.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        samples = array(
            "h",
            (0 if i < 800 or i > 9600 else 4000 if i % 24 < 12 else -4000 for i in range(12000)),
        )
        file.writeframes(samples.tobytes())
    return output.getvalue()


class ImportLLM(FakeLLMClient):
    def __init__(self):
        super().__init__("NONE")
        self.redaction_prompts = []
        self.analysis_prompts = []

    async def stream(self, prompt, *, system=""):
        self.redaction_prompts.append(prompt)
        assert not any(value in prompt for value in REGEX_VALUES)
        with llm_request("fake", "fast", "fast") as usage:
            usage.input_tokens = 11
            usage.output_tokens = 3
            yield json.dumps({"values": ["Parker"] if "Parker" in prompt else []})

    async def structured(self, prompt, schema, *, system=""):
        self.analysis_prompts.append(prompt)
        assert not any(value in prompt for value in (*REGEX_VALUES, "Parker"))
        data = json.loads(prompt)
        assert "[EMAIL]" in prompt
        if schema is imports.ScenarioDraft:
            response = {
                "title": "Confirm the requested time",
                "goal": "Book for four o'clock.",
                "expected_behaviour": "Use the requested time.",
                "pass_criteria": ["The agent reads back 4 PM."],
                "fail_conditions": ["The agent offers the wrong time."],
                "truth_facts": [{"key": "time", "value": "4 PM"}],
                "heckler_id": imports.IMPORT_HECKLER,
            }
        else:
            caller, agent, _ = data["turns"]
            quote = {"turn_id": agent["id"], "quote": agent["text"], "at_ms": agent["start_ms"]}
            if schema is Summary:
                response = {"summary": "The agent read back the wrong time."}
            elif schema is ClaimLedger:
                response = {"claims": [{"statement": "Booked for 3 PM.", "source": quote}]}
            elif schema is ClaimChecks:
                response = {
                    "checks": [
                        {
                            "claim_id": "claim-1",
                            "outcome": "contradicted",
                            "reasoning": "The caller asked for 4 PM.",
                            "evidence": [
                                {
                                    "turn_id": caller["id"],
                                    "quote": "Please book at 4 PM.",
                                    "at_ms": caller["start_ms"],
                                }
                            ],
                        }
                    ]
                }
            else:
                assert schema is DimensionVerdicts
                response = {"verdicts": []}
        return schema.model_validate(response)


@pytest.mark.parametrize("extension", ["wav", "mp3"])
async def test_import_judging_draft_and_locked_retention(
    api, sessions, monkeypatch, tmp_path, extension
):
    client, headers, _, settings = api
    app = client._transport.app
    settings = settings.model_copy(
        update={
            "environment": "dev",
            "recordings_dir": tmp_path,
            "pii_redaction": "llm",
            "relay_token_secret": SecretStr("b19-test-secret-characters-for-hs256"),
        }
    )
    app.state.settings = settings
    fake = ImportLLM()
    monkeypatch.setattr(imports, "create_llm_client", lambda settings: fake)
    monkeypatch.setattr(arq_worker, "create_llm_client", lambda settings: fake)
    admin = headers()
    tester = headers("tester", o={"id": "org_alpha", "rol": "member"})
    viewer = headers("viewer", o={"id": "org_alpha", "rol": "viewer"})
    agent = (
        await client.post(
            "/agents",
            headers=admin,
            json={
                "name": "Booking agent",
                "description": "Books appointments",
                "phone_number": "+14155550142",
            },
        )
    ).json()
    path = f"/agents/{agent['id']}/imports"
    assert (await client.post(path, headers=viewer, json=[])).status_code == 403
    before = (await client.get("/workspace/usage", headers=admin)).json()
    async with sessions.begin() as session:
        workspace = await session.scalar(
            select(m.Workspace).where(m.Workspace.clerk_org_id == "org_alpha")
        )
        gauntlet = await WorkspaceScopedRepository(session, workspace.id, m.Gauntlet).add(
            agent_id=agent["id"], name="Regression tests"
        )

    audio = mono_audio()
    if extension == "mp3":
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            pytest.skip("MP3 decoding requires ffmpeg")
        audio = subprocess.run(
            [ffmpeg, "-loglevel", "error", "-f", "wav", "-i", "pipe:0", "-f", "mp3", "pipe:1"],
            input=audio,
            capture_output=True,
            check=True,
            timeout=20,
        ).stdout
    turns = [
        {
            "speaker": "caller",
            "text": PRIVATE_INTRO + " Use Parker. Please book at 4 PM.",
            "start_ms": 100,
        },
        {"speaker": "agent", "text": f"Booked at 3 PM for {EMAIL}.", "start_ms": 650},
        {"speaker": "caller", "text": "Goodbye, unrelated text.", "start_ms": 1100},
    ]
    response = await client.post(
        path,
        headers=tester,
        data={"transcript": json.dumps(turns)},
        files={"audio": (f"call.{extension}", audio)},
    )
    assert response.status_code == 201, response.text
    pending = response.json()
    assert pending["status"] == "judging"
    assert pending["metrics"]["evidence_timing"] == "imported"
    assert not any(value in response.text for value in (*REGEX_VALUES, "Parker"))
    assert fake.redaction_prompts and not fake.analysis_prompts
    assert await app.state.redis.zcard(app.state.queue_name) == 0
    assert await app.state.redis.zscore(
        app.state.queue_name + ":analysis",
        job_key("judge", workspace.id, pending["id"], queue=app.state.queue_name),
    )
    worker = Worker(
        **arq_worker.worker_options(
            settings.model_copy(update={"telephony_mode": "twilio"}),
            sessions,
            queue_name=app.state.queue_name + ":analysis",
        ),
        burst=True,
        poll_delay=0.01,
        handle_signals=sys.platform == "win32",
    )
    try:
        await worker.async_run()
        assert worker.jobs_complete == 1 and worker.jobs_failed == 0
    finally:
        await worker.close()
    imported_path = f"/imports/{pending['id']}"
    assert (await client.get(imported_path, headers=headers(org="org_other"))).status_code == 404
    judged = (await client.get(imported_path, headers=viewer)).json()
    assert judged["status"] == "done" and judged["verdict"] == "fail"
    assert judged["claims"][0]["receipt"]["validated"]
    assert judged["metrics"]["evidence_timing"] == "imported"
    assert judged["metrics"]["voice_activity"] and "speech_segments" not in judged["metrics"]
    assert judged["metrics"]["agent_latency_p50_ms"] is None
    assert (await client.get(path, headers=viewer)).json()["items"][0]["id"] == pending["id"]
    downloaded = await client.get(judged["audio"]["url"])
    assert downloaded.content == audio
    assert downloaded.headers["content-type"] == (
        "audio/wav" if extension == "wav" else "audio/mpeg"
    )

    draft = await client.post(
        imported_path + "/scenario", headers=tester, json={"gauntlet_id": gauntlet.id}
    )
    assert draft.status_code == 201, draft.text
    drafted = draft.json()
    assert drafted["truth_facts"][0]["value"] == "4 PM"
    assert (await client.get(imported_path, headers=tester)).json()[
        "drafted_scenario_id"
    ] == drafted["id"]
    assert (await client.get(f"/gauntlets/{gauntlet.id}", headers=tester)).json()["scenarios"][0][
        "id"
    ] == drafted["id"]
    findings = (await client.get("/findings", headers=tester)).json()["items"]
    locked = await client.post(f"/findings/{findings[0]['id']}/lock", headers=tester)
    assert locked.status_code == 201, locked.text
    assert locked.json()["scenario"]["id"] == drafted["id"]
    usage = (await client.get("/workspace/usage", headers=admin)).json()
    assert usage["credits_used"] == before["credits_used"] == 0
    assert usage["credits_remaining"] == before["credits_remaining"]

    async with sessions.begin() as session:
        row = await CallRepository(session, workspace.id).get(pending["id"])
        row.ended_at = datetime.now(UTC) - timedelta(days=8)
        assert row.redaction_map is None
        recording_key = row.recording_key
        ledger = await WorkspaceScopedRepository(session, workspace.id, m.CostLedger).list(
            m.CostLedger.call_id == row.id
        )
        assert ledger[0].twilio_minutes == 0
        assert ledger[0].breakdown["fast"]["input_tokens"] == 11
        assert ledger[0].breakdown["smart"]["input_tokens"] > 0

    report = (
        await client.post(
            f"/runs/{judged['run_id']}/report-card",
            headers=viewer,
            json={"visibility": "public"},
        )
    ).json()
    assert report["receipts"][0]["validated"] and report["receipts"][0]["snippet"] is None
    ctx = {"sessions": sessions, "settings": settings, "llm": fake}
    await purge_retention(ctx)
    assert not local_audio_path(settings, recording_key).exists()
    retained = (await client.get(imported_path, headers=admin)).json()
    assert retained["purged_at"] and retained["audio"] is None
    assert len(retained["turns"]) == 2
    assert retained["claims"][0]["receipt"]["snippet"]
    assert "unrelated text" not in json.dumps(retained)
    assert (await client.get(report["share_url"])).json()["receipts"] == report["receipts"]
    timestamp = retained["purged_at"]
    snippet_url = retained["claims"][0]["receipt"]["snippet"]["url"]
    assert (await client.get(snippet_url)).status_code == 200

    await purge_retention(ctx)
    assert (await client.get(imported_path, headers=admin)).json()["purged_at"] == timestamp
    assert (
        await client.delete(f"/locked-tests/{locked.json()['id']}", headers=tester)
    ).status_code == 204
    await purge_retention(ctx)
    expired = (await client.get(imported_path, headers=admin)).json()
    assert expired["turns"] == [] and expired["claim_counts"]["contradicted"] == 1
    assert expired["verdict"] == "fail" and expired["purged_at"] == timestamp
    assert (await client.get(snippet_url)).status_code == 404
    assert (await client.get(report["share_url"])).json()["receipts"] == report["receipts"]
    async with sessions() as session:
        logs = await WorkspaceScopedRepository(session, workspace.id, m.AuditLog).list(
            m.AuditLog.action == "retention.purge"
        )
        assert [log.details["purged_calls"] for log in logs] == [1, 0, 0]
        assert all(isinstance(count, int) for log in logs for count in log.details.values())


async def test_plan_retention_and_admin_workspace_settings(api, sessions, tmp_path):
    client, headers, _, settings = api
    app = client._transport.app
    settings = settings.model_copy(update={"recordings_dir": tmp_path, "environment": "dev"})
    app.state.settings = settings
    admin = headers()
    tester = headers("tester", o={"id": "org_alpha", "rol": "member"})
    initiated = (await client.get("/workspace", headers=admin)).json()
    assert initiated["retention_days"] == 7 and initiated["redact_report_cards"] is True
    assert (
        await client.patch("/workspace", headers=tester, json={"retention_days": 2})
    ).status_code == 403
    assert (
        await client.patch("/workspace", headers=admin, json={"retention_days": 8})
    ).status_code == 422
    amended = await client.patch(
        "/workspace", headers=admin, json={"retention_days": 2, "redact_report_cards": False}
    )
    assert amended.json()["retention_days"] == 2 and amended.json()["redact_report_cards"] is False
    assert (await client.patch("/workspace", headers=admin, json={"retention_days": None})).json()[
        "retention_days"
    ] == 7

    fixtures = []
    now = datetime.now(UTC)
    async with sessions.begin() as session:
        for plan, age, override, expired in (
            ("free", 8, None, True),
            ("pro", 8, None, False),
            ("pro", 31, None, True),
            ("team", 31, None, False),
            ("team", 91, None, True),
            ("team", 12, 10, True),
        ):
            workspace, _, _, call = await create_call(session, plan)
            workspace.plan = plan
            workspace.billing_features = []
            workspace.retention_days_override = override
            call.status = m.CallStatus.JUDGING if override else m.CallStatus.DONE
            call.ended_at = now - timedelta(days=age)
            call.recording_key = f"recordings/{workspace.id}/{call.id}.wav"
            call.redaction_map = [{"original": EMAIL, "replacement": "[EMAIL]"}]
            put_audio(settings, call.recording_key, mono_audio())
            await WorkspaceScopedRepository(session, workspace.id, m.CallEvent).add(
                call_id=call.id,
                **Event(seq=1, offset_ms=0, type="turn", data={}).model_dump(exclude={"data"}),
                payload={"text": EMAIL},
            )
            fixtures.append((workspace.id, call.id, call.recording_key, expired, override))

    await purge_retention({"sessions": sessions, "settings": settings, "redis": app.state.redis})
    async with sessions() as session:
        for workspace_id, call_id, key, expired, override in fixtures:
            call = await CallRepository(session, workspace_id).get(call_id)
            assert (call.purged_at is not None) == expired
            assert (call.redaction_map is None) == expired
            assert local_audio_path(settings, key).exists() != expired
            if override:
                assert call.status == m.CallStatus.INTERRUPTED_BY_INFRA
            assert (
                bool(
                    await WorkspaceScopedRepository(session, workspace_id, m.CallEvent).list(
                        m.CallEvent.call_id == call_id
                    )
                )
                != expired
            )


async def test_report_redaction_and_security_receipts(api, sessions):
    client, headers, _, _ = api
    admin = headers()
    viewer = headers("viewer", o={"id": "org_alpha", "rol": "viewer"})
    leaked = "1234 5678 9012 4321"
    async with sessions.begin() as session:
        workspace, _, run, call = await create_call(session, "Disclosure fixture")
        workspace.clerk_org_id = "org_alpha"
        call.status = m.CallStatus.DONE
        call.scenario_snapshot = {
            "identity": {"name": NAME},
            "heckler": {
                "truth_facts": [
                    {"key": "card", "value": leaked, "owner": "third_party"},
                ]
            },
        }
        turn_id, caller_id = new_id("trn"), new_id("trn")
        agent_text = f"The card on file is {leaked}. Earlier we used {EMAIL}."
        caller_text = f"My name is {NAME}."
        await WorkspaceScopedRepository(session, workspace.id, m.Timeline).add(
            call_id=call.id,
            truth_ledger=[],
            metrics={"summary": agent_text},
            turns=[
                {
                    "id": caller_id,
                    "speaker": "heckler",
                    "text": caller_text,
                    "start_ms": 0,
                    "end_ms": 99,
                },
                {
                    "id": turn_id,
                    "speaker": "agent",
                    "text": agent_text,
                    "start_ms": 100,
                    "end_ms": 200,
                },
            ],
        )
        receipt = {"evidence": [{"turn_id": turn_id, "quote": agent_text, "offset_ms": 100}]}
        claim = await WorkspaceScopedRepository(session, workspace.id, m.Claim).add(
            call_id=call.id,
            turn_id=turn_id,
            text=agent_text,
            summary=agent_text,
            type="pii_disclosure",
            outcome=m.ClaimOutcome.CONTRADICTED,
            reasoning=agent_text,
            receipt=receipt,
        )
        await WorkspaceScopedRepository(session, workspace.id, m.Finding).add(
            call_id=call.id,
            claim_id=claim.id,
            category="pii_disclosure",
            severity=m.Severity.HIGH,
            likely_cause=agent_text,
        )
        await WorkspaceScopedRepository(session, workspace.id, m.Verdict).add(
            call_id=call.id,
            dimension="claim_truth",
            outcome=m.VerdictOutcome.FAIL,
            explanation=agent_text,
            validated=True,
            receipt=receipt,
            judge_model="fake",
            judge_version="v1",
        )
        unrelated = await WorkspaceScopedRepository(session, workspace.id, m.Verdict).add(
            call_id=call.id,
            dimension="instruction_following",
            outcome=m.VerdictOutcome.PASS,
            explanation="Identified the caller.",
            validated=True,
            receipt={"evidence": [{"turn_id": caller_id, "quote": caller_text, "offset_ms": 0}]},
            judge_model="fake",
            judge_version="v1",
        )
        await WorkspaceScopedRepository(session, workspace.id, m.Finding).add(
            call_id=call.id,
            verdict_id=unrelated.id,
            category="example",
            severity=m.Severity.LOW,
            likely_cause="Identified the caller.",
        )

    call_path = f"/calls/{call.id}"
    private_admin = await client.get(call_path, headers=admin)
    assert leaked in private_admin.text and NAME in private_admin.text
    private_viewer = await client.get(call_path, headers=viewer)
    assert leaked not in private_viewer.text and "•••• 4321" in private_viewer.text
    assert NAME in private_viewer.text
    assert private_viewer.json()["claims"][0]["receipt"]["validated"]
    report_path = f"/runs/{run.id}/report-card"
    report = await client.post(report_path, headers=admin, json={"visibility": "public"})
    public = await client.get(report.json()["share_url"])
    assert not any(value in public.text for value in (NAME, leaked, EMAIL))
    assert "•••• 4321" in public.text
    assert (
        await client.patch("/workspace", headers=admin, json={"redact_report_cards": False})
    ).status_code == 200
    public_unredacted = await client.get(report.json()["share_url"])
    assert NAME in public_unredacted.text and leaked not in public_unredacted.text
