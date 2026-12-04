"""Atomic Redis token bucket and expiring concurrency leases."""

import hashlib

from arq.connections import ArqRedis

_ACQUIRE = """
local t = redis.call('TIME')
local now = t[1] * 1000 + math.floor(t[2] / 1000)
local cps, workspace, target, lease = tonumber(ARGV[1]), tonumber(ARGV[2]),
    tonumber(ARGV[3]), tonumber(ARGV[4])
local call = ARGV[5]
for i = 2, 3 do
    redis.call('ZREMRANGEBYSCORE', KEYS[i], '-inf', now)
end
if redis.call('ZCARD', KEYS[2]) >= workspace or redis.call('ZCARD', KEYS[3]) >= target then
    return 0
end
local bucket = redis.call('HMGET', KEYS[1], 'tokens', 'at')
local tokens = math.min(cps, (tonumber(bucket[1]) or cps) +
    math.max(0, now - (tonumber(bucket[2]) or now)) * cps / 1000)
if tokens < 1 then
    return 0
end
redis.call('HSET', KEYS[1], 'tokens', tokens - 1, 'at', now)
redis.call('PEXPIRE', KEYS[1], 2000)
for i = 2, 3 do
    redis.call('ZADD', KEYS[i], now + lease, call)
    redis.call('PEXPIRE', KEYS[i], math.max(lease, redis.call('PTTL', KEYS[i])))
end
return 1
"""


def lease_keys(workspace_id: str, phone: str, prefix: str = "") -> tuple[str, str]:
    target = hashlib.sha256(phone.encode()).hexdigest()
    return (
        f"{prefix}heckle:capacity:workspace:{workspace_id}",
        f"{prefix}heckle:capacity:target:{target}",
    )


async def reserve(
    redis: ArqRedis,
    workspace_id: str,
    phone: str,
    call_id: str,
    *,
    cps: int,
    workspace_limit: int,
    target_limit: int,
    lease_seconds: int,
    prefix: str = "",
) -> bool:
    return bool(
        await redis.execute_command(  # type: ignore[no-untyped-call]
            "EVAL",
            _ACQUIRE,
            3,
            f"{prefix}heckle:capacity:cps",
            *lease_keys(workspace_id, phone, prefix),
            cps,
            workspace_limit,
            target_limit,
            lease_seconds * 1000,
            call_id,
        )
    )


async def release(
    redis: ArqRedis, workspace_id: str, phone: str, call_id: str, *, prefix: str = ""
) -> None:
    async with redis.pipeline() as pipe:
        for key in lease_keys(workspace_id, phone, prefix):
            pipe.zrem(key, call_id)
        await pipe.execute()
