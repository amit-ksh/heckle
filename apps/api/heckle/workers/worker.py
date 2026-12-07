"""Run the Heckle arq jobs. Run with python -m heckle.workers.worker."""

import argparse
import asyncio
from collections.abc import Callable, Coroutine
from functools import wraps
from typing import Any, Literal

import structlog
from arq import Retry, cron
from arq.connections import RedisSettings
from arq.worker import Worker, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.core.config import Settings
from heckle.core.database import database_engine
from heckle.core.logging import configure_logging, timing
from heckle.llm import FakeLLMClient, create_llm_client
from heckle.workers.alerts import deliver_alert
from heckle.workers.errors import JobError
from heckle.workers.generation import generate, regenerate
from heckle.workers.judging import judge
from heckle.workers.orchestrator import dial, hang_up_call
from heckle.workers.queue import ANALYSIS_QUEUE, QUEUE
from heckle.workers.recordings import store_recording
from heckle.workers.retention import purge_retention

log = structlog.get_logger(__name__)


def logged_job[T](
    job: Callable[..., Coroutine[Any, Any, T]],
) -> Callable[..., Coroutine[Any, Any, T]]:
    @wraps(job)
    async def run(ctx: dict[str, Any], workspace_id: str, id: str, *args: Any) -> T:
        with structlog.contextvars.bound_contextvars(
            job=job.__name__,
            job_id=ctx["job_id"],
            attempt=ctx["job_try"],
            workspace_id=workspace_id,
            item_id=id,
        ):
            log.info("worker_job_started")
            with timing("worker_job_finished") as fields:
                try:
                    result = await job(ctx, workspace_id, id, *args)
                except Retry as exc:
                    cause = exc.__cause__ or exc.__context__
                    reason = ctx.get("retry_reason") or (
                        type(cause).__name__ if cause else "retry_requested"
                    )
                    fields["status"] = "retry"
                    log.info("worker_job_retry", reason=reason, defer_ms=exc.defer_score)
                    raise
                except Exception as exc:
                    fields["status"] = "error"
                    log.exception("worker_job_failed")
                    if isinstance(exc, JobError):
                        raise
                    raise JobError.from_exception(
                        exc, "The background job could not finish."
                    ) from None
                except asyncio.CancelledError:
                    fields["status"] = "error"
                    raise
                else:
                    fields["status"] = "success"
                    return result

    return run


def worker_options(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession] | None = None,
    *,
    queue_name: str = QUEUE,
) -> dict[str, Any]:
    async def startup(ctx: dict[str, Any]) -> None:
        configure_logging(settings.sentry_dsn)
        ctx["settings"] = settings
        ctx["queue_name"] = queue_name.removesuffix(":analysis")
        if sessions is None:
            ctx["engine"] = database_engine(settings.database_url)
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
            [func(logged_job(dial), max_tries=1200, timeout=245)]
            if not queue_name.endswith(":analysis")
            else [
                func(logged_job(generate), max_tries=3, timeout=120),
                func(logged_job(regenerate), max_tries=3, timeout=120),
                func(logged_job(store_recording), max_tries=3, timeout=120, keep_result=0),
                func(logged_job(hang_up_call), max_tries=3, timeout=15),
                func(logged_job(judge), max_tries=32, timeout=180),
                func(logged_job(deliver_alert), max_tries=10, timeout=25, keep_result=0),
            ]
        ),
        "redis_settings": RedisSettings.from_dsn(settings.redis_url),
        "cron_jobs": [cron(purge_retention, name=f"{queue_name}:purge_retention", hour=3, minute=0)]
        if queue_name.endswith(":analysis")
        else [],
        "queue_name": queue_name,
        "max_jobs": 20,
        "on_startup": startup,
        "on_shutdown": shutdown,
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("dial", "analysis"))
    args = parser.parse_args()
    role: Literal["dial", "analysis"] = args.role
    queue = QUEUE if role == "dial" else ANALYSIS_QUEUE
    settings = Settings()
    worker = Worker(**worker_options(settings, queue_name=settings.redis_key_prefix + queue))
    try:
        await worker.async_run()
    finally:
        await worker.close()


if __name__ == "__main__":
    asyncio.run(main())
