"""Amazon Bedrock implementation of the provider-independent language model client.

Only the provider-agnostic Converse and ConverseStream APIs are used, so any text model that
Bedrock serves works without model-specific request bodies.
"""

import asyncio
import json
import re
import threading
from collections.abc import AsyncIterator
from typing import Any

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import ClientError  # type: ignore[import-untyped]
from pydantic import BaseModel, ValidationError

from heckle.core.config import Settings
from heckle.llm.client import LLMRefusal
from heckle.llm.structured import repair_output, serving_schema
from heckle.llm.usage import TokenUsage, llm_request

_BLOCKED_STOPS = {"content_filtered", "guardrail_intervened"}
_TOOL_NAME = "submit_result"
_FENCE = re.compile(r"^\s*```[a-zA-Z0-9_-]*\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL)
_DONE = object()


def bedrock_client(settings: Settings) -> Any:
    return boto3.client(
        "bedrock-runtime",
        region_name=settings.aws_region,
        config=Config(
            read_timeout=settings.llm_timeout_seconds,
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )


def _request(
    model: str, prompt: str, system: str, tool_config: dict[str, Any] | None = None
) -> dict[str, Any]:
    request: dict[str, Any] = {
        "modelId": model,
        "messages": [{"role": "user", "content": [{"text": prompt}]}],
    }
    if system:
        request["system"] = [{"text": system}]
    if tool_config:
        request["toolConfig"] = tool_config
    return request


def _add_usage(target: TokenUsage, usage: dict[str, Any] | None) -> None:
    if usage:
        target.input_tokens += int(usage.get("inputTokens") or 0)
        target.output_tokens += int(usage.get("outputTokens") or 0)


def _blocks(response: dict[str, Any]) -> list[dict[str, Any]]:
    message = (response.get("output") or {}).get("message") or {}
    return list(message.get("content") or [])


def _text(blocks: list[dict[str, Any]]) -> str:
    # reasoningContent blocks are ignored: only the answer text counts.
    return "".join(block["text"] for block in blocks if isinstance(block.get("text"), str))


def _is_validation_error(exc: ClientError) -> bool:
    return str((exc.response or {}).get("Error", {}).get("Code")) == "ValidationException"


def _json_from_text(text: str) -> object:
    candidate = text.strip()
    if fenced := _FENCE.match(candidate):
        candidate = fenced.group(1).strip()
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        start, end = candidate.find("{"), candidate.rfind("}")
        if start == -1 or end <= start:
            raise
        return json.loads(candidate[start : end + 1])


class BedrockLLMClient:
    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self.settings = settings
        # boto3 clients are thread-safe, so one client serves every request.
        self.client = client if client is not None else bedrock_client(settings)

    async def _converse(self, request: dict[str, Any], usage: TokenUsage) -> dict[str, Any]:
        response: dict[str, Any] = await asyncio.to_thread(self.client.converse, **request)
        _add_usage(usage, response.get("usage"))
        if response.get("stopReason") in _BLOCKED_STOPS:
            raise LLMRefusal("safety_block")
        return response

    async def _complete(self, prompt: str, system: str, usage: TokenUsage) -> str:
        response = await self._converse(
            _request(self.settings.llm_smart_model, prompt, system), usage
        )
        text = _text(_blocks(response))
        if not text.strip():
            raise LLMRefusal("empty_response")
        return text

    async def complete(self, prompt: str, *, system: str = "") -> str:
        with llm_request("bedrock", self.settings.llm_smart_model, "smart") as usage:
            return await self._complete(prompt, system, usage)

    async def stream(self, prompt: str, *, system: str = "") -> AsyncIterator[str]:
        model = self.settings.llm_fast_model
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[object] = asyncio.Queue()
        stop = threading.Event()

        def produce() -> None:
            try:
                response = self.client.converse_stream(**_request(model, prompt, system))
                events = response["stream"]
                try:
                    for event in events:
                        if stop.is_set():
                            break
                        loop.call_soon_threadsafe(queue.put_nowait, event)
                finally:
                    close = getattr(events, "close", None)
                    if callable(close):
                        close()
            except BaseException as exc:
                loop.call_soon_threadsafe(queue.put_nowait, exc)
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, _DONE)

        has_text = False
        stop_reason: str | None = None
        with llm_request("bedrock", model, "fast") as usage:
            loop.run_in_executor(None, produce)
            try:
                while (item := await queue.get()) is not _DONE:
                    if isinstance(item, BaseException):
                        raise item
                    assert isinstance(item, dict)
                    if delta := (item.get("contentBlockDelta") or {}).get("delta"):
                        if isinstance(delta.get("text"), str) and delta["text"]:
                            has_text = has_text or bool(delta["text"].strip())
                            yield delta["text"]
                    elif "messageStop" in item:
                        stop_reason = item["messageStop"].get("stopReason")
                    elif "metadata" in item:
                        _add_usage(usage, item["metadata"].get("usage"))
            finally:
                # An abandoned stream must not wait for the next network event.
                stop.set()
        if stop_reason in _BLOCKED_STOPS:
            raise LLMRefusal("safety_block")
        if not has_text:
            raise LLMRefusal("empty_response")

    async def structured[T: BaseModel](
        self, prompt: str, schema: type[T], *, system: str = ""
    ) -> T:
        model = self.settings.llm_smart_model
        full_schema = schema.model_json_schema()
        tool_config = {
            "tools": [
                {
                    "toolSpec": {
                        "name": _TOOL_NAME,
                        "description": "Submit the final structured result.",
                        "inputSchema": {"json": serving_schema(full_schema)},
                    }
                }
            ],
            "toolChoice": {"tool": {"name": _TOOL_NAME}},
        }
        with llm_request("bedrock", model, "smart") as usage:
            tool_input: object | None = None
            try:
                response = await self._converse(_request(model, prompt, system, tool_config), usage)
                for block in _blocks(response):
                    if isinstance(block.get("toolUse"), dict):
                        tool_input = block["toolUse"].get("input")
                        break
            except ClientError as exc:
                if not _is_validation_error(exc):
                    raise
            if tool_input is None:
                text = await self._complete(
                    f"{prompt}\n\nReturn only JSON matching this schema:\n"
                    f"{json.dumps(full_schema)}",
                    system,
                    usage,
                )
                try:
                    tool_input = _json_from_text(text)
                except json.JSONDecodeError as exc:
                    raise LLMRefusal("invalid_output") from exc
        try:
            return schema.model_validate(tool_input)
        except ValidationError:
            pass
        try:
            return schema.model_validate(repair_output(tool_input, full_schema))
        except ValidationError as exc:
            raise LLMRefusal("invalid_output") from exc
