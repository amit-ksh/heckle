"""Gemini implementation of the provider-independent language model client."""

import json
from collections.abc import AsyncIterator

from google import genai
from google.genai import types
from google.genai.errors import ClientError
from pydantic import BaseModel, ValidationError

from heckle.core.config import Settings
from heckle.llm.client import LLMRefusal
from heckle.llm.structured import repair_output, serving_schema
from heckle.llm.usage import llm_request

_BLOCKED = {
    types.FinishReason.SAFETY,
    types.FinishReason.RECITATION,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.SPII,
    types.FinishReason.IMAGE_SAFETY,
    types.FinishReason.MODEL_ARMOR,
}


def gemini_sdk(settings: Settings) -> genai.Client:
    key = settings.gemini_api_key.get_secret_value()
    if not key:
        raise ValueError("GEMINI_API_KEY is required")
    return genai.Client(
        api_key=key,
        enterprise=False,
        http_options=types.HttpOptions(
            timeout=settings.llm_timeout_seconds * 1000,
            retry_options=types.HttpRetryOptions(
                attempts=3,
                initial_delay=0.25,
                max_delay=2,
                http_status_codes=[408, 429, 500, 502, 503, 504],
            ),
        ),
    )


def _response_text(response: types.GenerateContentResponse) -> str:
    if (
        response.prompt_feedback
        and response.prompt_feedback.block_reason
        not in (
            None,
            types.BlockedReason.BLOCKED_REASON_UNSPECIFIED,
        )
    ) or any(candidate.finish_reason in _BLOCKED for candidate in response.candidates or []):
        raise LLMRefusal("safety_block")
    return response.text or ""


class GeminiLLMClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def complete(self, prompt: str, *, system: str = "") -> str:
        return await self._complete(
            prompt, types.GenerateContentConfig(system_instruction=system or None)
        )

    async def _complete(self, prompt: str, config: types.GenerateContentConfig) -> str:
        model = self.settings.llm_smart_model
        with llm_request("gemini", model, "smart") as usage, gemini_sdk(self.settings) as client:
            async with client.aio as sdk:
                response = await sdk.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=config,
                )
            if metadata := response.usage_metadata:
                usage.input_tokens = metadata.prompt_token_count or 0
                usage.output_tokens = (metadata.candidates_token_count or 0) + (
                    metadata.thoughts_token_count or 0
                )
            text = _response_text(response)
            if not text.strip():
                raise LLMRefusal("empty_response")
            return text

    async def stream(self, prompt: str, *, system: str = "") -> AsyncIterator[str]:
        has_text = False
        model = self.settings.llm_fast_model
        candidates = thoughts = 0
        with llm_request("gemini", model, "fast") as usage, gemini_sdk(self.settings) as client:
            async with client.aio as sdk:
                chunks = await sdk.models.generate_content_stream(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(system_instruction=system or None),
                )
                async for chunk in chunks:
                    if metadata := chunk.usage_metadata:
                        if metadata.prompt_token_count is not None:
                            usage.input_tokens = metadata.prompt_token_count
                        if metadata.candidates_token_count is not None:
                            candidates = metadata.candidates_token_count
                        if metadata.thoughts_token_count is not None:
                            thoughts = metadata.thoughts_token_count
                        usage.output_tokens = candidates + thoughts
                    if text := _response_text(chunk):
                        has_text = has_text or bool(text.strip())
                        yield text
            if not has_text:
                raise LLMRefusal("empty_response")

    async def structured[T: BaseModel](
        self, prompt: str, schema: type[T], *, system: str = ""
    ) -> T:
        full_schema = schema.model_json_schema()
        config = types.GenerateContentConfig(
            system_instruction=system or None,
            response_mime_type="application/json",
            response_json_schema=serving_schema(full_schema),
        )
        try:
            text = await self._complete(prompt, config)
        except ClientError as exc:
            message = (exc.message or "").lower()
            if exc.code != 400 or ("schema" not in message and "too many states" not in message):
                raise
            text = await self._complete(
                f"{prompt}\n\nReturn JSON matching this schema:\n{json.dumps(full_schema)}",
                config.model_copy(update={"response_json_schema": None}),
            )
        try:
            return schema.model_validate_json(text)
        except ValidationError:
            pass
        try:
            repaired = repair_output(json.loads(text), full_schema)
            return schema.model_validate_json(json.dumps(repaired))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise LLMRefusal("invalid_output") from exc
