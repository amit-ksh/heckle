"""Generate opaque, time-sortable identifiers within an entity prefix."""

import secrets
import time

_CROCKFORD_BASE32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_id(prefix: str) -> str:
    value = ((time.time_ns() // 1_000_000) << 80) | secrets.randbits(80)
    encoded = "".join(_CROCKFORD_BASE32[(value >> shift) & 31] for shift in range(125, -1, -5))
    return f"{prefix}_{encoded}"
