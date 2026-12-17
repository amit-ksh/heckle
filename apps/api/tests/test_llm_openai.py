import json

import httpx
import pytest
from pydantic import BaseModel, ValidationError
from test_deploy import VALID_PRODUCTION

from heckle.core.config import Settings
from heckle.llm import LLMRefusal, create_llm_client
from heckle.llm.openai import OpenAILLMClient
from heckle.llm.usage import collect_usage
from heckle.tools.list_models import list_models

KEY = "secret-provider-key"


class Result(BaseModel):
    result: int


def settings(**values):
    return Settings(
        _env_file=None,
        **{
            "llm_provider": "openai",
            "llm_base_url": "https://llm.example/v1/",
            "llm_api_key": KEY,
            "llm_fast_model": "fast-model",
            "llm_smart_model": "smart-model",
        }
        | values,
    )


def message(content=None, arguments=None, finish="stop"):
    body = {"role": "assistant", "content": content, "reasoning_content": "thinking"}
    if arguments is not None:
        body["tool_calls"] = [{"function": {"name": "submit_result", "arguments": arguments}}]
    return httpx.Response(
        200,
        json={
            "choices": [{"message": body, "finish_reason": finish}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4},
        },
    )


def sse(*events):
    lines = [f"data: {json.dumps(event)}\n\n" for event in events]
    return httpx.Response(200, text=": keep-alive\n\n" + "".join(lines) + "data: [DONE]\n\n")


def delta(finish=None, **fields):
    return {"choices": [{"delta": fields, "finish_reason": finish}]}


@pytest.fixture
def provider(monkeypatch):
    """Answer each request with the next queued reply and record what was sent."""
    monkeypatch.setattr("heckle.llm.openai._retry_delay", lambda *_: 0)

    def build(*replies, **values):
        sent = []
        queue = list(replies)

        def handle(request):
            sent.append(request)
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

        http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        return OpenAILLMClient(settings(**values), http), sent

    return build


def body(request):
    return json.loads(request.content)


def test_provider_is_chosen_by_configuration():
    assert isinstance(create_llm_client(settings()), OpenAILLMClient)


async def test_complete_uses_the_smart_model_url_key_and_options(provider):
    client, sent = provider(
        message("Done"), llm_smart_options={"reasoning_effort": "low", "model": "ignored"}
    )
    with collect_usage() as usage:
        assert await client.complete("Hi", system="Be brief") == "Done"
    assert str(sent[0].url) == "https://llm.example/v1/chat/completions"
    assert sent[0].headers["authorization"] == f"Bearer {KEY}"
    assert body(sent[0]) == {
        "reasoning_effort": "low",
        "model": "smart-model",
        "messages": [
            {"role": "system", "content": "Be brief"},
            {"role": "user", "content": "Hi"},
        ],
    }
    assert (usage.input_tokens, usage.output_tokens) == (3, 4)


async def test_stream_yields_text_only_and_counts_usage(provider):
    client, sent = provider(
        sse(
            delta(role="assistant", reasoning_content="hmm"),
            delta(content="Hello "),
            delta(content="there", finish="stop"),
            {"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 2}},
        ),
        llm_fast_options={"temperature": 0.5},
    )
    with collect_usage() as usage:
        assert [chunk async for chunk in client.stream("Hi")] == ["Hello ", "there"]
    request = body(sent[0])
    assert (request["model"], request["stream"], request["temperature"]) == (
        "fast-model",
        True,
        0.5,
    )
    assert (usage.input_tokens, usage.output_tokens) == (5, 2)


@pytest.mark.parametrize(
    ("finish", "reason"), [("content_filter", "safety_block"), ("stop", "empty_response")]
)
async def test_stream_refusals(provider, finish, reason):
    client, _ = provider(sse(delta(content="", finish=finish)))
    with pytest.raises(LLMRefusal) as refusal:
        [chunk async for chunk in client.stream("Hi")]
    assert refusal.value.reason == reason


async def test_structured_forces_the_tool_and_repairs_text_replies(provider):
    client, sent = provider(
        message(arguments='{"result": 1}'), message(content='```json\n{"result": 2}\n```')
    )
    assert (await client.structured("Check", Result)).result == 1
    request = body(sent[0])
    assert request["tool_choice"] == {"type": "function", "function": {"name": "submit_result"}}
    assert request["tools"][0]["function"]["parameters"]["required"] == ["result"]
    # A model that answers in text instead of calling the tool still works.
    assert (await client.structured("Check", Result)).result == 2
    assert len(sent) == 2


@pytest.mark.parametrize(
    "first", [httpx.Response(400, json={"error": "no tools"}), message(arguments="{broken")]
)
async def test_structured_falls_back_to_json_text(provider, first):
    client, sent = provider(first, message(content='{"result": 3}'))
    assert (await client.structured("Check", Result)).result == 3
    assert "tools" not in body(sent[1])
    assert "matching this schema" in body(sent[1])["messages"][-1]["content"]


async def test_structured_decodes_nested_values_sent_as_json_text(provider):
    class Nested(BaseModel):
        items: list[Result]

    client, sent = provider(message(arguments=json.dumps({"items": '[{"result": 4}]'})))
    assert (await client.structured("Check", Nested)).items[0].result == 4
    assert len(sent) == 1


async def test_structured_uses_short_ids_and_restores_them(provider):
    class Pick(BaseModel):
        heckler_id: str
        others: list[str]

    first, second = "hkl_" + "0" * 25 + "1", "trn_" + "0" * 25 + "2"
    client, sent = provider(
        message(arguments=json.dumps({"heckler_id": "hkl_1", "others": '["trn_2", "new"]'}))
    )
    picked = await client.structured(f"Use {first}, not {second}; repeat {first}", Pick)
    assert (picked.heckler_id, picked.others) == (first, [second, "new"])
    assert body(sent[0])["messages"][-1]["content"] == "Use hkl_1, not trn_2; repeat hkl_1"


async def test_structured_gets_one_corrected_attempt(provider):
    bad = message(arguments='{"result": "private words"}')
    client, sent = provider(bad, message(arguments='{"result": 5}'))
    assert (await client.structured("Check", Result)).result == 5
    follow_up = body(sent[1])["messages"][-1]["content"]
    assert "result: " in follow_up and "private words" not in follow_up

    client, sent = provider(bad, bad)
    with pytest.raises(LLMRefusal):
        await client.structured("Check", Result)
    assert len(sent) == 2


async def test_structured_rejects_unusable_output(provider):
    client, _ = provider(message(content="sorry"), message(content="still no"))
    with pytest.raises(LLMRefusal) as refusal:
        await client.structured("Check", Result)
    assert refusal.value.reason == "invalid_output"


async def test_retries_transient_failures_then_succeeds(provider):
    client, sent = provider(httpx.Response(429), httpx.ConnectError("down"), message("Done"))
    assert await client.complete("Hi") == "Done"
    assert len(sent) == 3


@pytest.mark.parametrize(("status", "attempts"), [(401, 1), (503, 3), (302, 1)])
async def test_failures_surface_without_the_key(provider, status, attempts):
    client, sent = provider(*[httpx.Response(status) for _ in range(attempts)])
    with pytest.raises(httpx.HTTPStatusError) as error:
        await client.complete("Hi")
    assert len(sent) == attempts
    assert KEY not in str(error.value)


def test_production_needs_a_secure_url_key_and_models():
    good = {
        **VALID_PRODUCTION,
        "llm_provider": "openai",
        "llm_base_url": "https://llm.example/v1",
        "llm_api_key": KEY,
    }
    assert KEY not in repr(Settings(_env_file=None, **good))
    for name, value in (
        ("llm_base_url", "http://llm.example/v1"),
        ("llm_api_key", ""),
        ("llm_fast_model", ""),
    ):
        with pytest.raises(ValidationError, match=name.upper()):
            Settings(_env_file=None, **good | {name: value})


def test_list_models_reads_the_configured_provider(monkeypatch, capsys):
    def get(url, **kwargs):
        assert url == "https://llm.example/v1/models"
        assert kwargs["headers"] == {"Authorization": f"Bearer {KEY}"}
        return httpx.Response(
            200, json={"data": [{"id": "b"}, {"id": "a"}]}, request=httpx.Request("GET", url)
        )

    monkeypatch.setattr("heckle.tools.list_models.httpx.get", get)
    list_models(settings())
    assert capsys.readouterr().out == "a\nb\n"
