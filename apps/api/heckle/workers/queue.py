"""Stable arq job IDs and workload routing."""

from arq.connections import ArqRedis
from redis.exceptions import RedisError

from heckle.api.errors import ApiError

QUEUE = "heckle:dial"
ANALYSIS_QUEUE = f"{QUEUE}:analysis"


async def enqueue(
    redis: ArqRedis,
    name: str,
    workspace_id: str,
    item_id: str,
    *args: object,
    queue: str = QUEUE,
) -> None:
    try:
        await redis.enqueue_job(
            name,
            workspace_id,
            item_id,
            *args,
            _job_id=f"{name}:{workspace_id}:{item_id}",
            _queue_name=queue if name == "dial" else f"{queue}:analysis",
        )
    except RedisError as exc:
        raise ApiError(503, "service_unavailable", "The job queue is unavailable") from exc
