"""Run the Heckle arq jobs. Run with python -m heckle.workers.worker."""

import argparse
import asyncio
from typing import Any, Literal

from arq.connections import RedisSettings
from arq.worker import Worker, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from heckle.core.config import Settings
from heckle.core.logging import configure_logging
from heckle.llm import FakeLLMClient, create_llm_client
from heckle.workers.generation import generate, regenerate
from heckle.workers.judging import judge
from heckle.workers.orchestrator import dial
from heckle.workers.queue import ANALYSIS_QUEUE, QUEUE
from heckle.workers.recordings import store_recording


def worker_options(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession] | None = None,
    *,
    queue_name: str = QUEUE,
) -> dict[str, Any]:
    async def startup(ctx: dict[str, Any]) -> None:
        ctx["settings"] = settings
        ctx["queue_name"] = queue_name.removesuffix(":analysis")
        if sessions is None:
            ctx["engine"] = create_async_engine(settings.database_url, pool_pre_ping=True)
            ctx["sessions"] = async_sessionmaker(ctx["engine"], expire_on_commit=False)
        else:
            ctx["sessions"] = sessions
        key = (
            settings.gemini_api_key
            if settings.llm_provider == "gemini"
            else settings.anthropic_api_key
        )
        ctx["llm"] = (
            FakeLLMClient("NONE")
            if settings.telephony_mode == "simulated" and not key.get_secret_value()
            else create_llm_client(settings)
        )

    async def shutdown(ctx: dict[str, Any]) -> None:
        if "engine" in ctx:
            await ctx["engine"].dispose()

    return {
        "functions": (
            [func(dial, max_tries=1200, timeout=245)]
            if not queue_name.endswith(":analysis")
            else [
                func(generate, max_tries=3, timeout=120),
                func(regenerate, max_tries=3, timeout=120),
                func(store_recording, max_tries=3, timeout=120, keep_result=0),
                func(judge, max_tries=6, timeout=180),
            ]
        ),
        "redis_settings": RedisSettings.from_dsn(settings.redis_url),
        "queue_name": queue_name,
        "max_jobs": 20,
        "on_startup": startup,
        "on_shutdown": shutdown,
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("dial", "analysis"))
    args = parser.parse_args()
    configure_logging()
    role: Literal["dial", "analysis"] = args.role
    queue = QUEUE if role == "dial" else ANALYSIS_QUEUE
    worker = Worker(**worker_options(Settings(), queue_name=queue))
    try:
        await worker.async_run()
    finally:
        await worker.close()


if __name__ == "__main__":
    asyncio.run(main())
