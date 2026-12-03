"""Anthropic fallback behind the same completion contract."""

from collections.abc import AsyncIterator

from anthropic import AsyncAnthropic
from pydantic import BaseModel, ValidationError

from heckle.core.config import Settings
from heckle.llm.client import LLMRefusal


def anthropic_sdk(settings: Settings) -> AsyncAnthropic:
    key = settings.anthropic_api_key.get_secret_value()
    if not key:
        raise ValueError("ANTHROPIC_API_KEY is required")
    return AsyncAnthropic(api_key=key, timeout=settings.llm_timeout_seconds, max_retries=2)


class AnthropicLLMClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def complete(self, prompt: str, *, system: str = "") -> str:
        async with anthropic_sdk(self.settings) as sdk:
            response = await sdk.messages.create(
                model=self.settings.llm_smart_model,
                max_tokens=4096,
                system=system,
                messages=[{"role": "user", "content": prompt}],
            )
        if response.stop_reason == "refusal":
            raise LLMRefusal("safety_block")
        text = "".join(block.text for block in response.content if block.type == "text")
        if not text.strip():
            raise LLMRefusal("empty_response")
        return text

    async def stream(self, prompt: str, *, system: str = "") -> AsyncIterator[str]:
        has_text = False
        async with anthropic_sdk(self.settings) as sdk:
            async with sdk.messages.stream(
                model=self.settings.llm_fast_model,
                max_tokens=4096,
                system=system,
                messages=[{"role": "user", "content": prompt}],
            ) as response:
                async for text in response.text_stream:
                    has_text = has_text or bool(text.strip())
                    yield text
                if (await response.get_final_message()).stop_reason == "refusal":
                    raise LLMRefusal("safety_block")
        if not has_text:
            raise LLMRefusal("empty_response")

    async def structured[T: BaseModel](
        self, prompt: str, schema: type[T], *, system: str = ""
    ) -> T:
        async with anthropic_sdk(self.settings) as sdk:
            try:
                response = await sdk.messages.parse(
                    model=self.settings.llm_smart_model,
                    max_tokens=4096,
                    system=system,
                    messages=[{"role": "user", "content": prompt}],
                    output_format=schema,
                )
            except ValidationError as exc:
                raise LLMRefusal("invalid_output") from exc
        if response.stop_reason == "refusal":
            raise LLMRefusal("safety_block")
        if response.parsed_output is None:
            raise LLMRefusal("empty_response")
        return response.parsed_output
