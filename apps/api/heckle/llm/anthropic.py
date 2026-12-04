"""Anthropic fallback behind the same completion contract."""

from collections.abc import AsyncIterator

from anthropic import AsyncAnthropic
from pydantic import BaseModel, ValidationError

from heckle.core.config import Settings
from heckle.llm.client import LLMRefusal
from heckle.llm.usage import llm_request


def anthropic_sdk(settings: Settings) -> AsyncAnthropic:
    key = settings.anthropic_api_key.get_secret_value()
    if not key:
        raise ValueError("ANTHROPIC_API_KEY is required")
    return AsyncAnthropic(api_key=key, timeout=settings.llm_timeout_seconds, max_retries=2)


class AnthropicLLMClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def complete(self, prompt: str, *, system: str = "") -> str:
        model = self.settings.llm_smart_model
        with llm_request("anthropic", model, "smart") as usage:
            async with anthropic_sdk(self.settings) as sdk:
                response = await sdk.messages.create(
                    model=model,
                    max_tokens=4096,
                    system=system,
                    messages=[{"role": "user", "content": prompt}],
                )
            usage.input_tokens = response.usage.input_tokens
            usage.output_tokens = response.usage.output_tokens
        if response.stop_reason == "refusal":
            raise LLMRefusal("safety_block")
        text = "".join(block.text for block in response.content if block.type == "text")
        if not text.strip():
            raise LLMRefusal("empty_response")
        return text

    async def stream(self, prompt: str, *, system: str = "") -> AsyncIterator[str]:
        has_text = False
        model = self.settings.llm_fast_model
        with llm_request("anthropic", model, "fast") as usage:
            async with (
                anthropic_sdk(self.settings) as sdk,
                sdk.messages.stream(
                    model=model,
                    max_tokens=4096,
                    system=system,
                    messages=[{"role": "user", "content": prompt}],
                ) as response,
            ):
                async for text in response.text_stream:
                    has_text = has_text or bool(text.strip())
                    yield text
                final = await response.get_final_message()
                usage.input_tokens = final.usage.input_tokens
                usage.output_tokens = final.usage.output_tokens
                if final.stop_reason == "refusal":
                    raise LLMRefusal("safety_block")
        if not has_text:
            raise LLMRefusal("empty_response")

    async def structured[T: BaseModel](
        self, prompt: str, schema: type[T], *, system: str = ""
    ) -> T:
        model = self.settings.llm_smart_model
        with llm_request("anthropic", model, "smart") as usage:
            try:
                async with anthropic_sdk(self.settings) as sdk:
                    response = await sdk.messages.parse(
                        model=model,
                        max_tokens=4096,
                        system=system,
                        messages=[{"role": "user", "content": prompt}],
                        output_format=schema,
                    )
            except ValidationError as exc:
                raise LLMRefusal("invalid_output") from exc
            usage.input_tokens = response.usage.input_tokens
            usage.output_tokens = response.usage.output_tokens
        if response.stop_reason == "refusal":
            raise LLMRefusal("safety_block")
        if response.parsed_output is None:
            raise LLMRefusal("empty_response")
        return response.parsed_output
