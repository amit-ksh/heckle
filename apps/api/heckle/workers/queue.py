"""Stable arq job IDs and workload routing."""

from arq.connections import ArqRedis
from redis.exceptions import RedisError

from heckle.api.errors import ApiError

QUEUE = "heckle:dial"
ANALYSIS_QUEUE = f"{QUEUE}:analysis"


def job_key(
    name: str, workspace_id: str, item_id: str, attempt: str = "", *, queue: str = QUEUE
) -> str:
    key = f"{name}:{workspace_id}:{item_id}"
    if queue != QUEUE:
        key = f"{queue}:{key}"
    return f"{key}:{attempt}" if attempt else key


async def enqueue(
    redis: ArqRedis,
    name: str,
    workspace_id: str,
    item_id: str,
    *args: object,
    queue: str = QUEUE,
    attempt: str = "",
) -> None:
    try:
        await redis.enqueue_job(
            name,
            workspace_id,
            item_id,
            *args,
            _job_id=job_key(name, workspace_id, item_id, attempt, queue=queue),
            _queue_name=queue if name == "dial" else f"{queue}:analysis",
        )
    except RedisError as exc:
        raise ApiError(503, "service_unavailable", "The job queue is unavailable") from exc
