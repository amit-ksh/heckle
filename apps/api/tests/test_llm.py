import asyncio
import json
import threading
import time
from unittest.mock import MagicMock

import pytest
from arq.jobs import Job
from botocore.exceptions import ClientError
from pydantic import BaseModel
from sqlalchemy import select
from test_api import api as api
from test_api import run_analysis_worker
from test_b8 import demo_api as demo_api
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.api.imports import ScenarioDraft
from heckle.api.schemas import ScenarioCreate
from heckle.core.config import Settings
from heckle.core.logging import configure_logging
from heckle.domain.models import Workspace
from heckle.judge.analysis import ClaimChecks, ClaimLedger, DimensionVerdicts, Summary
from heckle.llm import FakeLLMClient, LLMRefusal, create_llm_client
from heckle.llm.bedrock import BedrockLLMClient
from heckle.llm.structured import serving_schema
from heckle.tools.list_models import list_models
from heckle.workers.generation import GeneratedGauntlet, fallback
from heckle.workers.queue import job_key


class Result(BaseModel):
    result: int


def text_response(text, **extra):
    return {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
        "stopReason": "end_turn",
        "usage": {"inputTokens": 1, "outputTokens": 2},
    } | extra


def tool_response(payload, name="submit_result"):
    return {
        "output": {
            "message": {
                "role": "assistant",
                "content": [
                    {"reasoningContent": {"reasoningText": {"text": "thinking"}}},
                    {"toolUse": {"toolUseId": "t1", "name": name, "input": payload}},
                ],
            }
        },
        "stopReason": "tool_use",
        "usage": {"inputTokens": 5, "outputTokens": 7},
    }


def deltas(*words, stop="end_turn", usage=None):
    events = [{"contentBlockStart": {"start": {}, "contentBlockIndex": 0}}]
    events += [
        {"contentBlockDelta": {"delta": {"text": word}, "contentBlockIndex": 0}} for word in words
    ]
    events += [
        {"contentBlockStop": {"contentBlockIndex": 0}},
        {"messageStop": {"stopReason": stop}},
    ]
    events.append({"metadata": {"usage": usage or {"inputTokens": 1, "outputTokens": 2}}})
    return events


def provider_error(code, message, status=400):
    return ClientError(
        {
            "Error": {"Code": code, "Message": message},
            "ResponseMetadata": {"HTTPStatusCode": status},
        },
        "Converse",
    )


class StubBedrock:
    """A boto3 bedrock-runtime client that never touches the network."""

    def __init__(self):
        self.calls = []
        self.stream_calls = []
        self.converse_result = text_response("Complete")
        self.stream_events = deltas("A", "B")

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        result = self.converse_result
        if callable(result):
            result = result(**kwargs)
        if isinstance(result, Exception):
            raise result
        return result

    def converse_stream(self, **kwargs):
        self.stream_calls.append(kwargs)
        events = self.stream_events
        if isinstance(events, Exception):
            raise events
        return {"stream": iter(events) if isinstance(events, list) else events(**kwargs)}


@pytest.fixture
def bedrock(monkeypatch):
    stub = StubBedrock()
    constructor = MagicMock(return_value=stub)
    monkeypatch.setattr("heckle.llm.bedrock.boto3.client", constructor)
    settings = Settings(
        _env_file=None,
        llm_provider="bedrock",
        llm_fast_model="fast-model",
        llm_smart_model="smart-model",
    )
    return create_llm_client(settings), stub, constructor, settings


def test_provider_selection(bedrock):
    client, _, _, settings = bedrock
    assert isinstance(client, BedrockLLMClient)
    assert isinstance(
        create_llm_client(settings.model_copy(update={"llm_provider": "fake"})), FakeLLMClient
    )


def test_bedrock_client_is_built_once_with_region_timeout_and_retries(bedrock):
    client, stub, constructor, _ = bedrock
    assert client.client is stub
    constructor.assert_called_once()
    args, kwargs = constructor.call_args
    assert args == ("bedrock-runtime",)
    assert kwargs["region_name"] == "ap-southeast-2"
    assert kwargs["config"].read_timeout == 30
    assert kwargs["config"].retries == {"max_attempts": 3, "mode": "standard"}


async def test_complete_uses_the_smart_model_and_only_sends_non_empty_system(bedrock):
    client, stub, _, _ = bedrock
    assert await client.complete("Judge", system="System") == "Complete"
    first = stub.calls[-1]
    assert first["modelId"] == "smart-model"
    assert first["system"] == [{"text": "System"}]
    assert first["messages"] == [{"role": "user", "content": [{"text": "Judge"}]}]
    await client.complete("Judge")
    assert "system" not in stub.calls[-1]


async def test_reasoning_blocks_are_ignored(bedrock):
    client, stub, _, _ = bedrock
    stub.converse_result = text_response("x") | {
        "output": {
            "message": {
                "content": [
                    {"reasoningContent": {"reasoningText": {"text": "private chain of thought"}}},
                    {"text": "Answer"},
                ]
            }
        }
    }
    assert await client.complete("Think") == "Answer"
    stub.converse_result = text_response("x") | {
        "output": {
            "message": {"content": [{"reasoningContent": {"reasoningText": {"text": "only"}}}]}
        }
    }
    with pytest.raises(LLMRefusal, match="empty_response"):
        await client.complete("Think")


async def test_stream_yields_deltas_in_order_using_the_fast_model(bedrock):
    client, stub, _, _ = bedrock
    stub.stream_events = deltas("Hel", "lo ", "there", "!")
    assert [word async for word in client.stream("Hello", system="Be brief")] == [
        "Hel",
        "lo ",
        "there",
        "!",
    ]
    call = stub.stream_calls[-1]
    assert call["modelId"] == "fast-model" and call["system"] == [{"text": "Be brief"}]
    assert stub.calls == []


async def test_stream_delivers_the_first_delta_before_the_stream_ends(bedrock):
    client, stub, _, _ = bedrock
    release = threading.Event()

    def slow_stream(**_):
        yield {"contentBlockDelta": {"delta": {"text": "first"}}}
        release.wait(5)
        yield {"contentBlockDelta": {"delta": {"text": "second"}}}
        yield {"messageStop": {"stopReason": "end_turn"}}

    stub.stream_events = slow_stream
    ticks = 0

    async def ticker():
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0.005)

    background = asyncio.create_task(ticker())
    try:
        chunks = client.stream("Hello")
        assert await asyncio.wait_for(anext(chunks), 2) == "first"
        before = ticks
        await asyncio.sleep(0.05)
        assert ticks > before, "the event loop was blocked while the stream was open"
        release.set()
        assert [word async for word in chunks] == ["second"]
    finally:
        release.set()
        background.cancel()


async def test_abandoning_a_stream_stops_the_worker_thread(bedrock):
    client, stub, _, _ = bedrock
    consumed = []

    def endless(**_):
        for index in range(10_000):
            consumed.append(index)
            time.sleep(0.001)
            yield {"contentBlockDelta": {"delta": {"text": "x"}}}

    stub.stream_events = endless
    chunks = client.stream("Hello")
    assert await anext(chunks) == "x"
    await chunks.aclose()
    await asyncio.sleep(0.1)
    settled = len(consumed)
    await asyncio.sleep(0.1)
    assert len(consumed) == settled < 10_000


async def test_structured_forces_a_tool_with_the_serving_schema(bedrock):
    client, stub, _, _ = bedrock
    stub.converse_result = tool_response({"result": 3})
    assert await client.structured("Count", Result, system="System") == Result(result=3)
    call = stub.calls[-1]
    assert call["modelId"] == "smart-model" and call["system"] == [{"text": "System"}]
    config = call["toolConfig"]
    assert config["toolChoice"] == {"tool": {"name": "submit_result"}}
    spec = config["tools"][0]["toolSpec"]
    assert spec["name"] == "submit_result"
    assert spec["inputSchema"]["json"] == {
        "type": "object",
        "properties": {"result": {"type": "integer"}},
        "required": ["result"],
    }
    assert len(stub.calls) == 1


@pytest.mark.parametrize(
    "failure",
    [
        provider_error("ValidationException", "The provided tool schema is not supported"),
        "no tool call",
    ],
)
async def test_structured_falls_back_to_json_in_the_prompt(bedrock, failure):
    client, stub, _, _ = bedrock
    fenced = text_response('Here you go:\n```json\n{"result": 4}\n```')

    def respond(**kwargs):
        if "toolConfig" in kwargs:
            return failure if isinstance(failure, Exception) else text_response("I cannot")
        assert '"result"' in kwargs["messages"][0]["content"][0]["text"]
        return fenced

    stub.converse_result = respond
    assert await client.structured("Count", Result) == Result(result=4)
    assert len(stub.calls) == 2 and "toolConfig" not in stub.calls[1]
    stub.converse_result = lambda **kwargs: (
        text_response("not json at all")
        if "toolConfig" not in kwargs
        else failure
        if isinstance(failure, Exception)
        else text_response("nope")
    )
    with pytest.raises(LLMRefusal, match="invalid_output"):
        await client.structured("Count", Result)


async def test_structured_does_not_retry_other_provider_errors(bedrock):
    client, stub, _, _ = bedrock
    stub.converse_result = provider_error("ThrottlingException", "Too many requests", 429)
    with pytest.raises(ClientError):
        await client.structured("Count", Result)
    assert len(stub.calls) == 1


async def test_refusals_map_to_typed_reasons(bedrock):
    client, stub, _, _ = bedrock
    for stop in ("content_filtered", "guardrail_intervened"):
        stub.converse_result = text_response("partial", stopReason=stop)
        with pytest.raises(LLMRefusal, match="safety_block"):
            await client.complete("Check")
        with pytest.raises(LLMRefusal, match="safety_block"):
            await client.structured("Check", Result)
        stub.stream_events = deltas("partial", stop=stop)
        with pytest.raises(LLMRefusal, match="safety_block"):
            async for _ in client.stream("Check"):
                pass
    stub.converse_result = text_response(" ")
    with pytest.raises(LLMRefusal, match="empty_response"):
        await client.complete("Check")
    stub.stream_events = deltas()
    with pytest.raises(LLMRefusal, match="empty_response"):
        async for _ in client.stream("Check"):
            pytest.fail("An empty stream emitted a chunk")
    stub.converse_result = tool_response({"result": "invalid"})
    with pytest.raises(LLMRefusal, match="invalid_output"):
        await client.structured("Check", Result)


async def test_stream_errors_surface_in_the_caller(bedrock):
    client, stub, _, _ = bedrock
    stub.stream_events = provider_error("ThrottlingException", "Slow down", 429)
    with pytest.raises(ClientError):
        async for _ in client.stream("Check"):
            pass

    def broken(**_):
        yield {"contentBlockDelta": {"delta": {"text": "A"}}}
        raise ConnectionError("stream dropped")

    stub.stream_events = broken
    seen = []
    with pytest.raises(ConnectionError):
        async for word in client.stream("Check"):
            seen.append(word)
    assert seen == ["A"]


async def test_bedrock_logs_provider_usage(bedrock, capsys):
    configure_logging()
    client, stub, _, _ = bedrock
    stub.stream_events = deltas("A", "B", usage={"inputTokens": 30, "outputTokens": 8})
    assert [chunk async for chunk in client.stream("Check")] == ["A", "B"]
    logged = json.loads(capsys.readouterr().out)
    assert (logged["provider"], logged["model"], logged["tier"]) == (
        "bedrock",
        "fast-model",
        "fast",
    )
    assert (logged["input_tokens"], logged["output_tokens"]) == (30, 8)
    assert logged["duration_ms"] >= 0
    await client.complete("Check")
    logged = json.loads(capsys.readouterr().out)
    assert (logged["tier"], logged["input_tokens"], logged["output_tokens"]) == ("smart", 1, 2)
    stub.converse_result = lambda **kwargs: (
        provider_error("ValidationException", "schema")
        if "toolConfig" in kwargs
        else text_response('{"result": 1}')
    )
    await client.structured("Check", Result)
    logged = json.loads(capsys.readouterr().out)
    assert (logged["input_tokens"], logged["output_tokens"]) == (1, 2)


def test_list_models_lists_models_and_inference_profiles(monkeypatch, capsys):
    stub = MagicMock()
    stub.list_foundation_models.return_value = {"modelSummaries": [{"modelId": "text-model"}]}
    stub.get_paginator.return_value.paginate.return_value = [
        {"inferenceProfileSummaries": [{"inferenceProfileId": "profile-1"}]}
    ]
    constructor = MagicMock(return_value=stub)
    monkeypatch.setattr("heckle.tools.list_models.boto3.client", constructor)
    list_models(Settings(_env_file=None))
    assert capsys.readouterr().out == "text-model\nprofile-1\n"
    assert constructor.call_args.args == ("bedrock",)
    assert constructor.call_args.kwargs["region_name"] == "ap-southeast-2"
    stub.list_foundation_models.assert_called_once_with(byOutputModality="TEXT")


@pytest.mark.parametrize(
    "model",
    [
        GeneratedGauntlet,
        ScenarioCreate,
        ScenarioDraft,
        Summary,
        ClaimLedger,
        ClaimChecks,
        DimensionVerdicts,
    ],
)
def test_bedrock_serving_schema_has_bounded_constraints(model):
    def visit(value, depth=0):
        if isinstance(value, dict):
            assert {"minimum", "maximum", "maxItems", "pattern", "format", "enum"}.isdisjoint(value)
            assert depth <= 12
            for child in value.values():
                visit(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                visit(child, depth + 1)

    schema = serving_schema(model.model_json_schema())
    assert schema["type"] == "object"
    assert schema["properties"]
    visit(schema)


async def test_bedrock_repairs_nested_import_dials_before_validation(bedrock):
    client, stub, _, _ = bedrock
    draft = {
        "title": "Book a visit",
        "goal": "Book a visit on Friday",
        "expected_behaviour": "Confirm the date",
        "pass_criteria": ["Confirm Friday"],
        "fail_conditions": ["Confirm a different day"],
        "custom_heckler": {
            "name": "Taylor Example",
            "attitude": "Friendly",
            "what_it_tests": "Date confirmation",
            "traits": {"goal_style": "Direct", "pace": "Slow", "patience": "High"},
            "behaviour_rules": [{"instruction": "Ask for Friday"}],
            "dials": {"hostility": -2, "patience": 12},
            "category": "unknown",
            "notes": "Extra model commentary",
        },
    }
    stub.converse_result = tool_response(draft)
    output = await client.structured("Draft a scenario", ScenarioDraft)
    assert output.custom_heckler.dials.hostility == 0
    assert output.custom_heckler.dials.patience == 10
    assert output.custom_heckler.category == "behaviour"
    assert len(stub.calls) == 1
    draft["heckler_id"] = "hkl_00000000000000000000000001"
    stub.converse_result = tool_response(draft)
    with pytest.raises(LLMRefusal, match="invalid_output"):
        await client.structured("Draft a scenario", ScenarioDraft)


async def test_bedrock_does_not_repair_evidence_timestamps(bedrock):
    client, stub, _, _ = bedrock
    stub.converse_result = tool_response(
        {
            "claims": [
                {
                    "statement": "Booked Friday",
                    "source": {"turn_id": "t1", "quote": "Booked Friday", "at_ms": -1},
                }
            ]
        }
    )
    with pytest.raises(LLMRefusal, match="invalid_output"):
        await client.structured("Extract claims", ClaimLedger)


def test_worker_errors_name_throttling_and_provider_outages():
    from heckle.workers.errors import JobError

    throttled = JobError.from_exception(provider_error("ThrottlingException", "x", 429), "Failed")
    assert throttled.message == "The provider is rate limited. Try again later."
    unavailable = JobError.from_exception(
        provider_error("ServiceUnavailableException", "x", 503), "F"
    )
    assert unavailable.message == "The provider is temporarily unavailable. Try again later."
    assert (
        JobError.from_exception(provider_error("ThrottlingException", "x", 400), "F").status_code
        == 429
    )


def use_bedrock(settings, bedrock_settings):
    settings.llm_provider = "bedrock"
    settings.llm_fast_model = bedrock_settings.llm_fast_model
    settings.llm_smart_model = bedrock_settings.llm_smart_model


async def test_regeneration_exposes_a_safe_provider_failure(demo_api, sessions, bedrock):
    _, stub, _, bedrock_settings = bedrock
    client, headers, agent, _ = demo_api
    settings = client._transport.app.state.settings
    use_bedrock(settings, bedrock_settings)
    stub.converse_result = provider_error("ThrottlingException", "private provider detail", 429)
    auth = headers()
    gauntlets = (await client.get(f"/gauntlets?agent_id={agent['id']}", headers=auth)).json()
    booking = next(row for row in gauntlets["items"] if row["name"] == "Booking basics")
    original = booking["scenarios"][0]
    path = f"/scenarios/{original['id']}/regenerate"
    queued = await client.post(path, headers=auth)
    assert queued.status_code == 202, queued.text
    await run_analysis_worker(client, sessions)
    result = (await client.get(f"{path}/{queued.json()['job_id']}", headers=auth)).json()
    assert result["status"] == "failed"
    assert result["generation_error"] == "The provider is rate limited. Try again later."
    assert result["scenario"] is None


@pytest.mark.parametrize("unavailable", [False, True])
async def test_gauntlet_generation_through_worker(api, sessions, bedrock, unavailable):
    _, stub, _, bedrock_settings = bedrock
    client, headers, _, settings = api
    use_bedrock(settings, bedrock_settings)
    scenarios = fallback(5).model_dump(mode="json")["scenarios"]
    scenarios[0]["severity"] = "unknown"
    scenarios[0]["max_call_duration_ms"] = 4_000_000
    scenarios[0]["truth_facts"] = [{"key": f"fact_{i}", "value": "example"} for i in range(21)]
    scenarios[1]["max_call_duration_ms"] = 119_999

    def converse(**kwargs):
        if unavailable:
            return provider_error("ServiceUnavailableException", "private provider detail", 503)
        if "toolConfig" in kwargs:
            return provider_error("ValidationException", "The tool schema is too complex")
        prompt = kwargs["messages"][0]["content"][0]["text"]
        assert "max_call_duration_ms" in prompt and "scenario_count" in prompt
        return text_response(json.dumps({"scenarios": scenarios}))

    stub.converse_result = converse
    auth = headers()
    agent = await client.post(
        "/agents",
        headers=auth,
        json={
            "name": "Support",
            "description": "Books appointments",
            "phone_number": "+14155550142",
        },
    )
    assert agent.status_code == 201, agent.text
    started = await client.post(
        f"/agents/{agent.json()['id']}/gauntlets:generate", headers=auth, json={}
    )
    assert started.status_code == 201, started.text
    gauntlet_id = started.json()["id"]
    await run_analysis_worker(client, sessions)
    detail = (await client.get(f"/gauntlets/{gauntlet_id}", headers=auth)).json()
    if unavailable:
        assert detail["generation_status"] == "failed"
        assert detail["scenarios"] == []
        assert detail.get("generation_error")
        assert "private provider detail" not in detail["generation_error"]
        app = client._transport.app
        async with sessions() as session:
            workspace_id = await session.scalar(
                select(Workspace.id).where(Workspace.scope_key == "org_alpha")
            )
        job = Job(
            job_key("generate", workspace_id, gauntlet_id, queue=app.state.queue_name),
            app.state.redis,
            _queue_name=f"{app.state.queue_name}:analysis",
        )
        result = await job.result_info()
        assert result is not None and not result.success
        assert result.result.status_code == 503
        assert len(stub.calls) == 3
    else:
        assert detail["generation_status"] == "ready"
        assert detail["generation_error"] is None
        assert len(detail["scenarios"]) == 5
        repaired = next(row for row in detail["scenarios"] if row["title"] == scenarios[0]["title"])
        assert repaired["severity"] == "medium"
        assert repaired["max_call_duration_ms"] == 3_600_000
        assert len(repaired["truth_facts"]) == 20
        rounded = next(row for row in detail["scenarios"] if row["title"] == scenarios[1]["title"])
        assert rounded["max_call_duration_ms"] == 120_000
        assert len(stub.calls) == 2
