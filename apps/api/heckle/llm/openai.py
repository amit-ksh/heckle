"""Client for any provider with an OpenAI-compatible chat completions API.

Nothing here is specific to one provider: the base URL, key, models and extra request options all
come from settings, so changing provider is a configuration change.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
from pydantic import BaseModel

from heckle.core.config import Settings
from heckle.llm.client import LLMRefusal
from heckle.llm.structured import json_from_text, request_output, serving_schema
from heckle.llm.usage import TokenUsage, llm_request

_TOOL_NAME = "submit_result"
_ATTEMPTS = 3
_MAX_RETRY_SECONDS = 10.0
# Statuses a provider returns when the model can't do forced tool calls.
_UNSUPPORTED = {400, 404, 422}


def _retryable(status: int) -> bool:
    return status in (408, 409, 429) or status >= 500


def _retry_delay(attempt: int, response: httpx.Response | None = None) -> float:
    after = response.headers.get("retry-after", "") if response is not None else ""
    try:
        return min(max(float(after), 0), _MAX_RETRY_SECONDS)
    except ValueError:
        return 0.5 * float(2**attempt)


def _add_usage(target: TokenUsage, usage: dict[str, Any] | None) -> None:
    if usage:
        target.input_tokens += int(usage.get("prompt_tokens") or 0)
        target.output_tokens += int(usage.get("completion_tokens") or 0)


class OpenAILLMClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        key = settings.llm_api_key.get_secret_value().strip()
        self.http = http or httpx.AsyncClient(timeout=settings.llm_timeout_seconds)
        self.url = settings.llm_base_url.rstrip("/") + "/chat/completions"
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}

    def _body(
        self, model: str, options: dict[str, Any], prompt: str, system: str, **extra: Any
    ) -> dict[str, Any]:
        messages = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": prompt})
        return {**options, "model": model, "messages": messages, **extra}

    async def _open(self, body: dict[str, Any], *, stream: bool) -> httpx.Response:
        """Send the request, retrying only failures that happen before any reply is read."""
        for attempt in range(_ATTEMPTS):
            last = attempt == _ATTEMPTS - 1
            request = self.http.build_request("POST", self.url, json=body, headers=self.headers)
            try:
                response = await self.http.send(request, stream=stream)
            except httpx.TransportError:
                if last:
                    raise
                await asyncio.sleep(_retry_delay(attempt))
                continue
            if response.is_success:
                return response
            await response.aclose()
            if last or not _retryable(response.status_code):
                response.raise_for_status()
                raise httpx.HTTPStatusError(
                    f"Unexpected status {response.status_code}", request=request, response=response
                )
            await asyncio.sleep(_retry_delay(attempt, response))
        raise AssertionError("unreachable")

    async def _message(
        self, prompt: str, system: str, usage: TokenUsage, **extra: Any
    ) -> dict[str, Any]:
        settings = self.settings
        body = self._body(
            settings.llm_smart_model, settings.llm_smart_options, prompt, system, **extra
        )
        data = (await self._open(body, stream=False)).json()
        _add_usage(usage, data.get("usage"))
        choice = (data.get("choices") or [{}])[0]
        if choice.get("finish_reason") == "content_filter":
            raise LLMRefusal("safety_block")
        return choice.get("message") or {}

    async def _complete(self, prompt: str, system: str, usage: TokenUsage) -> str:
        text = (await self._message(prompt, system, usage)).get("content")
        if not isinstance(text, str) or not text.strip():
            raise LLMRefusal("empty_response")
        return text

    async def complete(self, prompt: str, *, system: str = "") -> str:
        with llm_request("openai", self.settings.llm_smart_model, "smart") as usage:
            return await self._complete(prompt, system, usage)

    async def stream(self, prompt: str, *, system: str = "") -> AsyncIterator[str]:
        settings = self.settings
        body = self._body(
            settings.llm_fast_model,
            settings.llm_fast_options,
            prompt,
            system,
            stream=True,
            stream_options={"include_usage": True},
        )
        has_text = False
        finish: str | None = None
        with llm_request("openai", settings.llm_fast_model, "fast") as usage:
            response = await self._open(body, stream=True)
            try:
                async for line in response.aiter_lines():
                    payload = line.removeprefix("data:").strip()
                    if not line.startswith("data:") or not payload:
                        continue
                    if payload == "[DONE]":
                        break
                    event = json.loads(payload)
                    _add_usage(usage, event.get("usage"))
                    for choice in event.get("choices") or []:
                        finish = choice.get("finish_reason") or finish
                        # Reasoning arrives in other fields and is ignored.
                        text = (choice.get("delta") or {}).get("content")
                        if isinstance(text, str) and text:
                            has_text = has_text or bool(text.strip())
                            yield text
            finally:
                await response.aclose()
        if finish == "content_filter":
            raise LLMRefusal("safety_block")
        if not has_text:
            raise LLMRefusal("empty_response")

    async def structured[T: BaseModel](
        self, prompt: str, schema: type[T], *, system: str = ""
    ) -> T:
        full_schema = schema.model_json_schema()
        tool = {
            "type": "function",
            "function": {
                "name": _TOOL_NAME,
                "description": "Submit the final structured result.",
                "parameters": serving_schema(full_schema),
            },
        }

        async def ask(text: str) -> object:
            with llm_request("openai", self.settings.llm_smart_model, "smart") as usage:
                try:
                    message = await self._message(
                        text,
                        system,
                        usage,
                        tools=[tool],
                        tool_choice={"type": "function", "function": {"name": _TOOL_NAME}},
                    )
                    calls = message.get("tool_calls") or []
                    raw = calls[0]["function"]["arguments"] if calls else message.get("content")
                    output: object = json_from_text(raw) if isinstance(raw, str) else raw
                    if output is not None:
                        return output
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code not in _UNSUPPORTED:
                        raise
                except json.JSONDecodeError:
                    pass
                reply = await self._complete(
                    f"{text}\n\nReturn only JSON matching this schema:\n"
                    f"{json.dumps(serving_schema(full_schema))}",
                    system,
                    usage,
                )
                try:
                    return json_from_text(reply)
                except json.JSONDecodeError as exc:
                    raise LLMRefusal("invalid_output") from exc

        return await request_output(schema, prompt, ask)
