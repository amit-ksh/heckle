"""Provider-independent language model interface and configured client."""

from heckle.core.config import Settings
from heckle.llm.bedrock import BedrockLLMClient
from heckle.llm.client import FakeLLMClient, LLMClient, LLMRefusal
from heckle.llm.openai import OpenAILLMClient

__all__ = ["FakeLLMClient", "LLMClient", "LLMRefusal", "create_llm_client"]


def create_llm_client(settings: Settings) -> LLMClient:
    if settings.llm_provider == "fake":
        return FakeLLMClient("NONE")
    if settings.llm_provider == "openai":
        return OpenAILLMClient(settings)
    return BedrockLLMClient(settings)
