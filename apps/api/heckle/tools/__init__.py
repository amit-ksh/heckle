"""Backend maintenance commands."""

from heckle.core.config import Settings
from heckle.llm import LLMClient, create_llm_client


def live_client(settings: Settings) -> LLMClient | None:
    if settings.llm_provider == "fake":
        print("Skipping live LLM checks because LLM_PROVIDER is fake.")
        return None
    key = {
        "gemini": settings.gemini_api_key,
        "anthropic": settings.anthropic_api_key,
    }[settings.llm_provider]
    if not key.get_secret_value():
        print(f"Skipping live LLM checks because {settings.llm_provider.upper()}_API_KEY is unset.")
        return None
    return create_llm_client(settings)
