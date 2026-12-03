"""Print the model IDs available to the configured provider credentials."""

import asyncio

from heckle.core.config import Settings
from heckle.llm.anthropic import anthropic_sdk
from heckle.llm.gemini import gemini_sdk


async def list_models(settings: Settings) -> None:
    if settings.llm_provider == "anthropic":
        async with anthropic_sdk(settings) as sdk:
            async for entry in sdk.models.list():
                print(entry.id)
        return
    with gemini_sdk(settings) as client:
        async with client.aio as sdk:
            async for model in await sdk.models.list():
                if model.name:
                    print(model.name)


if __name__ == "__main__":
    asyncio.run(list_models(Settings()))
