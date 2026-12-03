"""Language model contract, Anthropic placeholder, and offline test client."""

from collections.abc import AsyncIterator
from typing import Protocol

from pydantic import BaseModel


class LLMClient(Protocol):
    async def complete(self, prompt: str, *, system: str = "") -> str: ...

    def stream(self, prompt: str, *, system: str = "") -> AsyncIterator[str]: ...

    async def structured[T: BaseModel](
        self, prompt: str, schema: type[T], *, system: str = ""
    ) -> T: ...


class AnthropicLLMClient:
    """Placeholder until the provider integration is implemented."""

    async def complete(self, prompt: str, *, system: str = "") -> str:
        raise NotImplementedError("Anthropic integration is not implemented")

    def stream(self, prompt: str, *, system: str = "") -> AsyncIterator[str]:
        raise NotImplementedError("Anthropic integration is not implemented")

    async def structured[T: BaseModel](
        self, prompt: str, schema: type[T], *, system: str = ""
    ) -> T:
        raise NotImplementedError("Anthropic integration is not implemented")


class FakeLLMClient:
    """Return a configured response without making network requests."""

    def __init__(self, response: str) -> None:
        self.response = response

    async def complete(self, prompt: str, *, system: str = "") -> str:
        return self.response

    async def stream(self, prompt: str, *, system: str = "") -> AsyncIterator[str]:
        yield self.response

    async def structured[T: BaseModel](
        self, prompt: str, schema: type[T], *, system: str = ""
    ) -> T:
        return schema.model_validate_json(self.response)
