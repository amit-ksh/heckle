"""Backend maintenance commands."""

from heckle.core.config import Settings
from heckle.llm import LLMClient, create_llm_client


def live_client(settings: Settings) -> LLMClient | None:
    if settings.llm_provider == "fake":
        print("Skipping live LLM checks because LLM_PROVIDER is fake.")
        return None
    if not (settings.llm_fast_model and settings.llm_smart_model):
        print("Skipping live LLM checks because LLM_FAST_MODEL or LLM_SMART_MODEL is unset.")
        return None
    return create_llm_client(settings)
