"""Redis transport for gateway events."""

from __future__ import annotations

from redis.asyncio import Redis

from heckle.gateway.events import Event, EventSink


def stream_sink(redis: Redis[bytes], prefix: str = "") -> EventSink:
    async def append(call_id: str, event: Event) -> None:
        key = f"{prefix}call:{call_id}"
        async with redis.pipeline() as pipe:
            pipe.xadd(key, {"event": event.model_dump_json()})
            pipe.expire(key, 7 * 86400)
            await pipe.execute()

    return append
