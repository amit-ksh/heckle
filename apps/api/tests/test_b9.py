import json
import os
import wave
from array import array
from datetime import UTC, datetime, timedelta
from functools import partial
from io import BytesIO
from types import SimpleNamespace
from urllib.parse import urlsplit
from xml.etree.ElementTree import fromstring

import httpx
import pytest
from arq import Retry
from pydantic import SecretStr
from test_api import api as api
from test_data_model import create_call
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions
from twilio.http.http_client import TwilioHttpClient
from twilio.http.response import Response
from twilio.request_validator import RequestValidator

from heckle.core.config import Settings
from heckle.core.ids import new_id
from heckle.domain import models as m
from heckle.domain.repo import CallRepository, WorkspaceScopedRepository
from heckle.gateway.events import Event
from heckle.gateway.relay import Play
from heckle.gateway.streams import stream_sink
from heckle.llm import FakeLLMClient
from heckle.telephony.provider import DialCall, TwilioTelephony
from heckle.tools.twilio_smoke import require_configuration
from heckle.workers.judging import judge
from heckle.workers.orchestrator import dial, hang_up_call
from heckle.workers.queue import job_key
from heckle.workers.recordings import store_recording

CALL_SID = "CA" + "9" * 32
RECORDING_SID = "RE" + "5" * 32
BURSTS = (
    ("agent", 100, 500, "When should I book?"),
    ("heckler", 620, 1000, "Please move that to 4 PM."),
    ("agent", 1260, 1700, "You're booked for Tuesday at 3 PM."),
    ("heckler", 1500, 1900, "Thanks, goodbye."),
)


def fixture_wav():
    samples = array("h")
    for index in range(8000 * 6):
        ms = index // 8
        for speaker in ("agent", "heckler"):
            loud = any(start <= ms < end for side, start, end, _ in BURSTS if side == speaker)
            samples.append((2600 if index % 32 < 16 else -2600) if loud else 0)
    output = BytesIO()
    with wave.open(output, "wb") as file:
        file.setparams((2, 2, 8000, 0, "NONE", "not compressed"))
        file.writeframes(samples.tobytes())
    return output.getvalue()


@pytest.fixture
async def setup(api, sessions):
    client, headers, _, settings = api
    app = client._transport.app
    settings = settings.model_copy(
        update={
            "telephony_mode": "twilio",
            "twilio_caller_id": "+12025550149",
            "twilio_machine_detection": "DetectMessageEnd",
            "telephony_price_per_minute_cents": 40,
            "relay_token_secret": SecretStr("test-relay-key-long-enough-for-hs256"),
        }
    )
    app.state.settings = settings
    async with sessions.begin() as session:
        workspace, _, run, call = await create_call(session, "Twilio fixture")
        workspace.clerk_org_id = "org_alpha"
        call.status = m.CallStatus.DIALING
    ctx = {
        "settings": settings,
        "sessions": sessions,
        "redis": app.state.redis,
        "queue_name": app.state.queue_name,
        "job_try": 1,
        "llm": FakeLLMClient("NONE"),
    }

    async def post(path, data, *, tamper=None):
        url = f"/twilio/{path}?workspace_id={workspace.id}&call_id={call.id}"
        form = {"AccountSid": settings.twilio_account_sid, "CallSid": CALL_SID} | data
        signature = RequestValidator(
            settings.twilio_auth_token.get_secret_value()
        ).compute_signature(settings.public_base_url + url, form)
        return await client.post(
            "http://private-proxy.local" + url,
            data=form | (tamper or {}),
            headers={"X-Twilio-Signature": signature},
        )

    return client, headers, ctx, workspace.id, run, call, post


async def test_twilio_create_answer_and_cancel_use_real_http_shapes(setup, sessions, monkeypatch):
    client, headers, ctx, workspace, run, call, post = setup
    snapshot = {
        "id": new_id("hkl"),
        "name": "Fixture",
        "attitude": "Steady",
        "what_it_tests": "Booking",
        "is_library": True,
        "created_at": datetime.now(UTC).isoformat(),
        "voice": "en-US-Wavenet-F",
        "traits": {"pace": "steady", "patience": "high", "goal_style": "direct"},
        "behaviour_rules": [{"instruction": "Ask to book."}],
    }
    async with sessions.begin() as session:
        row = await CallRepository(session, workspace).get(call.id)
        row.scenario_snapshot = {"max_call_duration_ms": 73_000, "heckler": snapshot}

    requests = []

    def sdk_http(self, method, url, *, data, **kwargs):
        requests.append((method, url, data))
        return Response(201, json.dumps({"sid": CALL_SID}))

    monkeypatch.setattr(TwilioHttpClient, "request", sdk_http)
    sid = await TwilioTelephony(ctx["settings"]).place_call(
        DialCall(call.id, workspace, "+12025550123", 73)
    )
    assert sid == CALL_SID
    method, url, form = requests[0]
    assert method == "POST" and url.endswith("/Calls.json")
    assert form["TimeLimit"] == 73
    assert form["Record"] == "true" and form["RecordingChannels"] == "dual"
    assert form["RecordingTrack"] == "both" and form["Trim"] == "do-not-trim"
    assert form["MachineDetection"] == "DetectMessageEnd"
    for field, path in (
        ("Url", "answer"),
        ("StatusCallback", "status"),
        ("RecordingStatusCallback", "recording"),
    ):
        assert (
            form[field]
            == f"https://api.example/twilio/{path}?workspace_id={workspace}&call_id={call.id}"
        )

    denied = await post(
        "answer", {"AnsweredBy": "human"}, tamper={"AnsweredBy": "machine_end_beep"}
    )
    assert denied.status_code == 403
    accepted = await post("answer", {"AnsweredBy": "human"})
    assert accepted.status_code == 200, accepted.text
    relay = fromstring(accepted.text).find("./Connect/ConversationRelay")
    assert relay.attrib["url"].startswith(ctx["settings"].gateway_public_wss + "/relay/")
    assert relay.attrib["voice"] == "en-US-Wavenet-F"
    assert relay.attrib["includeInPrompt"] == "turn-state"

    cancelled = await client.post(f"/runs/{run.id}/cancel", headers=headers())
    assert cancelled.status_code == 200, cancelled.text
    key = job_key("hang_up_call", workspace, call.id, queue=ctx["queue_name"])
    assert await ctx["redis"].zscore(ctx["queue_name"] + ":analysis", key) is not None
    await hang_up_call(ctx, workspace, call.id)
    assert requests[-1][1].endswith(f"/Calls/{CALL_SID}.json")
    assert requests[-1][2] == {"Status": "completed"}


@pytest.mark.parametrize(
    ("provider_status", "status"),
    [
        ("busy", "couldnt_connect"),
        ("failed", "couldnt_connect"),
        ("no-answer", "no_answer"),
        ("canceled", "cancelled"),
    ],
)
async def test_terminal_status_wins_over_late_answer(setup, sessions, provider_status, status):
    _, _, _, workspace, _, call, post = setup
    for value in (provider_status, "in-progress", provider_status):
        ack = await post("status", {"CallStatus": value, "CallDuration": "0"})
        assert ack.status_code == 200, ack.text
    async with sessions() as session:
        row = await CallRepository(session, workspace).get(call.id)
        assert row.status == status
        events = await WorkspaceScopedRepository(session, workspace, m.CallEvent).list(
            m.CallEvent.call_id == call.id
        )
        assert len(events) == 2


async def test_watchdog_hangs_up_expired_call(setup, sessions, monkeypatch):
    client, headers, ctx, workspace, _, call, _ = setup
    async with sessions.begin() as session:
        agents = await WorkspaceScopedRepository(session, workspace, m.Agent).list()
        (agent,) = agents
        agent.authorisation_kind = m.AuthorisationKind.OWNED
        agent.authorisation_attested_by = "user_alex"
        row = await CallRepository(session, workspace).get(call.id)
        row.status = m.CallStatus.QUEUED
        row.scenario_snapshot = {"max_call_duration_ms": 30_000}

    requests = []

    def sdk_http(self, method, url, *, data, **kwargs):
        requests.append((method, url, data))
        return Response(200, json.dumps({"sid": CALL_SID}))

    monkeypatch.setattr(TwilioHttpClient, "request", sdk_http)
    clock = iter([10, 80])
    monkeypatch.setattr("heckle.workers.orchestrator.monotonic", lambda: next(clock))
    await dial(ctx, workspace, call.id)
    call_body = (await client.get(f"/calls/{call.id}", headers=headers())).json()
    assert call_body["status"] == "timed_out" and call_body["verdicts"] == []
    key = job_key("hang_up_call", workspace, call.id, queue=ctx["queue_name"])
    assert await ctx["redis"].zscore(ctx["queue_name"] + ":analysis", key) is not None
    await hang_up_call(ctx, workspace, call.id)
    assert requests[0][2]["TimeLimit"] == 30
    assert requests[-1][2] == {"Status": "completed"}


async def test_voicemail_never_judges_or_debits_credits(setup, sessions):
    client, headers, ctx, workspace, _, call, post = setup
    for _ in range(2):
        answer = await post("answer", {"AnsweredBy": "machine_end_beep"})
        assert answer.status_code == 200, answer.text
        assert fromstring(answer.text).find("Hangup") is not None
    ack = await post("status", {"CallStatus": "completed", "CallDuration": "63"})
    assert ack.status_code == 200, ack.text
    await judge(ctx, workspace, call.id)
    result = (await client.get(f"/calls/{call.id}", headers=headers())).json()
    assert result["status"] == "voicemail" and result["verdicts"] == []
    assert result["duration_ms"] == 63_000
    assert result["actual_cost_cents"] == 80
    key = job_key("judge", workspace, call.id, queue=ctx["queue_name"])
    assert await ctx["redis"].zscore(ctx["queue_name"] + ":analysis", key) is None
    usage = (await client.get("/workspace/usage", headers=headers())).json()
    assert usage["credits_used"] == 0


async def stream_fixture(ctx, call_id):
    sink = stream_sink(ctx["redis"], ctx["settings"].redis_key_prefix)
    data = [
        (
            "setup",
            0,
            {
                "call_id": call_id,
                "target": "twilio",
                "persona": "mind_changer",
                "agent_bug": None,
                "simulated": False,
            },
        ),
        ("truth_initial", 0, {"time": "15:00"}),
        ("truth_change", 1000, {"field": "time", "from": "15:00", "to": "16:00", "at": 1000}),
        *[
            (
                "turn",
                end + 15,
                {"speaker": speaker, "text": line, "start_ms": start + 40, "end_ms": end + 40},
            )
            for speaker, start, end, line in BURSTS
        ],
        ("end", 2000, {"reason": "goodbye"}),
    ]
    for seq, (kind, offset, fields) in enumerate(sorted(data, key=lambda item: item[1]), 1):
        await sink(call_id, Event(seq=seq, type=kind, offset_ms=offset, data=fields))


@pytest.mark.parametrize("local", [False, True])
async def test_audio_evidence_and_signed_receipts(setup, sessions, monkeypatch, tmp_path, local):
    client, headers, ctx, workspace, run, call, post = setup
    recording = fixture_wav()
    reads = []

    def media(request):
        reads.append(request)
        assert request.url.path.endswith(f"/Recordings/{RECORDING_SID}.wav")
        assert request.url.params["RequestedChannels"] == "2"
        assert request.headers["Authorization"].startswith("Basic ")
        return httpx.Response(200, content=recording)

    provider_http = SimpleNamespace(
        AsyncClient=partial(httpx.AsyncClient, transport=httpx.MockTransport(media))
    )
    with monkeypatch.context() as patch:
        patch.setattr("heckle.telephony.provider.httpx", provider_http)
        monkeypatch.setattr("heckle.evidence.audio.shutil.which", lambda exe: None)
        monkeypatch.setattr("heckle.evidence.audio.import_module", __import_missing)
        store = {}
        presigns = []

        class S3:
            def put_object(self, *, Bucket, Key, Body, ContentType):
                assert ContentType == "audio/wav"
                store[Key] = Body

            def get_object(self, *, Bucket, Key):
                return {"Body": BytesIO(store[Key])}

            def generate_presigned_url(self, operation, *, Params, ExpiresIn):
                assert operation == "get_object" and ExpiresIn == 300
                assert Params["Key"] in store
                presigns.append(Params["Key"])
                return f"https://r2.example/{Params['Key']}?signed=1"

        if local:
            ctx["settings"].environment = "dev"
            ctx["settings"].recordings_dir = tmp_path
            monkeypatch.setattr("heckle.storage.recording_client", lambda settings: None)
        else:
            monkeypatch.setattr("heckle.storage.recording_client", lambda settings: S3())

        await stream_fixture(ctx, call.id)
        recording_form = {
            "RecordingSid": RECORDING_SID,
            "RecordingStatus": "completed",
            "RecordingDuration": "6",
        }
        if local:
            ack = await post("recording", recording_form)
            assert ack.status_code == 200, ack.text
        for value in ("completed", "in-progress", "completed"):
            ack = await post(
                "status", {"CallStatus": value, **({} if local else {"CallDuration": "61"})}
            )
            assert ack.status_code == 200, ack.text
        with pytest.raises(Retry):
            await judge(ctx, workspace, call.id)

        for _ in range(2):
            ack = await post("recording", recording_form)
            assert ack.status_code == 200, ack.text
        await store_recording(ctx, workspace, call.id, RECORDING_SID)
        await store_recording(ctx, workspace, call.id, RECORDING_SID)
        assert len(reads) == 1
        await judge(ctx, workspace, call.id)

    response = await client.get(f"/calls/{call.id}", headers=headers())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "done" and body["duration_ms"] == (6000 if local else 61_000)
    assert body["actual_cost_cents"] == (40 if local else 80)
    metrics = body["metrics"]
    assert metrics["evidence_timing"] == "audio"
    assert metrics["agent_latency_p50_ms"] == pytest.approx(260, abs=50)
    assert metrics["agent_latency_p95_ms"] == pytest.approx(260, abs=50)
    assert metrics["speech_segments"]["agent"] == [
        {"start_ms": 100, "end_ms": 500},
        {"start_ms": 1260, "end_ms": 1700},
    ]
    assert metrics["overlaps"] == [{"start_ms": 1500, "end_ms": 1700}]
    assert metrics["talk_over_ms"] == 200 and metrics["interruptions"]["heckler"] == 1
    assert metrics["silences"] == [{"start_ms": 1900, "end_ms": 6000}]
    assert sum(metrics["talk_ratio"].values()) == pytest.approx(1)
    assert body["verdict"] == "fail" and body["claims"][0]["severity"] == "high"
    evidence = body["claims"][0]["receipt"]["evidence"]
    assert evidence[0]["offset_ms"] == 1260
    assert evidence[0]["snippet"]["start_ms"] == 0
    assert evidence[0]["snippet"]["end_ms"] == 3200
    for quote in evidence:
        snippet = quote["snippet"]
        assert datetime.fromisoformat(snippet["expires_at"]) > datetime.now(UTC)
        if local:
            playback = await client.get(urlsplit(snippet["url"]).path)
            assert playback.status_code == 200
            assert (await client.get(urlsplit(snippet["url"]).path + "bad")).status_code == 404
            audio = playback.content
        else:
            audio = store[urlsplit(snippet["url"]).path.lstrip("/")]
        with wave.open(BytesIO(audio), "rb") as file:
            assert file.getnchannels() == 1
            assert (
                file.getnframes() * 1000 // file.getframerate()
                == snippet["end_ms"] - snippet["start_ms"]
            )
    keys = (
        (str(path.relative_to(tmp_path)).replace(os.sep, "/") for path in tmp_path.rglob("*.wav"))
        if local
        else store
    )
    assert {key.split("/")[-1] for key in keys if key.startswith("snippets/")} == {
        quote["turn_id"] + ".wav" for quote in evidence
    }

    report = await client.post(
        f"/runs/{run.id}/report-card", headers=headers(), json={"visibility": "public"}
    )
    assert report.status_code == 200, report.text
    presigns.clear()
    shared = (await client.get(report.json()["share_url"])).json()
    shared_snippets = [
        quote["snippet"] for receipt in shared["receipts"] for quote in receipt["evidence"]
    ]
    assert shared_snippets
    assert set(presigns) == (
        {urlsplit(item["url"]).path.lstrip("/") for item in shared_snippets} if not local else set()
    )
    usage = (await client.get("/workspace/usage", headers=headers())).json()
    assert usage["credits_used"] == (1 if local else 2)
    async with sessions() as session:
        events = await WorkspaceScopedRepository(session, workspace, m.CallEvent).list(
            m.CallEvent.call_id == call.id, m.CallEvent.type == "twilio.recording.completed"
        )
        assert len(events) == 1


def __import_missing(module):
    raise ModuleNotFoundError(module)


async def test_recording_timeout_falls_back_to_relay(setup, sessions):
    client, headers, ctx, workspace, _, call, post = setup
    await stream_fixture(ctx, call.id)
    await post("status", {"CallStatus": "completed", "CallDuration": "3"})
    async with sessions.begin() as session:
        row = await CallRepository(session, workspace).get(call.id)
        row.ended_at = datetime.now(UTC) - timedelta(minutes=2)
    await judge(ctx, workspace, call.id)
    body = (await client.get(f"/calls/{call.id}", headers=headers())).json()
    assert body["metrics"]["evidence_timing"] == "relay_events"
    assert body["metrics"]["evidence_timing_reason"] == "recording_timeout"
    assert body["claims"][0]["receipt"]["snippet"] is None


def test_missing_credentials_exit_before_any_smoke_io():
    with pytest.raises(SystemExit, match=r"TWILIO_ACCOUNT_SID.*TWILIO_AUTH_TOKEN.*README.md"):
        require_configuration(Settings(_env_file=None, twilio_account_sid="", twilio_auth_token=""))


def test_twilio_play_message_contract():
    assert Play(source="https://media.example/turn.wav", loop=1, preemptible=True).model_dump(
        mode="json"
    ) == {
        "type": "play",
        "source": "https://media.example/turn.wav",
        "loop": 1,
        "preemptible": True,
        "interruptible": True,
    }
