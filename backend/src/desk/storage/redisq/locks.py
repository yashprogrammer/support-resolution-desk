"""One worker per chat."""
import uuid

from desk.storage.redisq.connection import client

_RELEASE = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) end return 0"
_EXTEND = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('pexpire', KEYS[1], ARGV[2]) end return 0"


async def lock(shop: str, conversation: str, ttl_ms: int = 45000) -> str | None:
    token = uuid.uuid4().hex
    return token if await client().set(f"lock:{shop}:{conversation}", token, nx=True, px=ttl_ms) else None


async def extend(shop: str, conversation: str, token: str, ttl_ms: int = 45000) -> None:
    await client().eval(_EXTEND, 1, f"lock:{shop}:{conversation}", token, ttl_ms)


async def unlock(shop: str, conversation: str, token: str) -> None:
    await client().eval(_RELEASE, 1, f"lock:{shop}:{conversation}", token)
