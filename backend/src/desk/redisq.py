"""Redis has five jobs: queue, chat lock, live replies, limits and the answer cache.
It only ever holds what can be rebuilt from PostgreSQL."""
import array
import functools
import json
import time
import uuid

import redis.asyncio as redis
from redis.exceptions import ResponseError

from desk import config

STREAM, GROUP = config.env("QUEUE_STREAM", "desk:jobs"), "workers"


@functools.cache
def client() -> redis.Redis:
    return redis.from_url(config.REDIS_URL, decode_responses=True, health_check_interval=30, socket_timeout=30)


# ---- queue (Streams) ----
async def ensure_group() -> None:
    try:
        await client().xgroup_create(STREAM, GROUP, id="0", mkstream=True)
    except ResponseError as error:
        if "BUSYGROUP" not in str(error):
            raise


async def push(job_id: str, shop: str) -> None:
    await client().xadd(STREAM, {"job": job_id, "shop": shop}, maxlen=10000, approximate=True)


async def pull(consumer: str, idle_ms: int = 60000, block_ms: int = 2000):
    """One entry: first an abandoned one from a dead worker, otherwise the next new one."""
    try:
        claimed = await client().xautoclaim(STREAM, GROUP, consumer, min_idle_time=idle_ms, start_id="0-0", count=1)
        if claimed[1]:
            entry, fields = claimed[1][0]
            return entry, fields
        got = await client().xreadgroup(GROUP, consumer, {STREAM: ">"}, count=1, block=block_ms)
    except ResponseError as error:
        if "NOGROUP" not in str(error):
            raise
        await ensure_group()            # Redis was wiped
        return None
    return got[0][1][0] if got else None


async def ack(entry: str) -> None:
    async with client().pipeline(transaction=False) as p:
        p.xack(STREAM, GROUP, entry)
        p.xdel(STREAM, entry)
        await p.execute()


# ---- one worker per chat ----
_RELEASE = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) end return 0"
_EXTEND = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('pexpire', KEYS[1], ARGV[2]) end return 0"


async def lock(shop: str, conversation: str, ttl_ms: int = 45000) -> str | None:
    token = uuid.uuid4().hex
    return token if await client().set(f"lock:{shop}:{conversation}", token, nx=True, px=ttl_ms) else None


async def extend(shop: str, conversation: str, token: str, ttl_ms: int = 45000) -> None:
    await client().eval(_EXTEND, 1, f"lock:{shop}:{conversation}", token, ttl_ms)


async def unlock(shop: str, conversation: str, token: str) -> None:
    await client().eval(_RELEASE, 1, f"lock:{shop}:{conversation}", token)


# ---- live replies (Pub/Sub) ----
def channel(shop: str, conversation: str) -> str:
    return f"live:{shop}:{conversation}"


async def publish(shop: str, conversation: str, event: dict) -> None:
    await client().publish(channel(shop, conversation), json.dumps(event, default=str))


# ---- limits ----
async def allow(key: str, limit: int, seconds: int) -> bool:
    bucket = f"rate:{key}:{int(time.time() // seconds)}"
    async with client().pipeline(transaction=True) as p:
        p.incr(bucket)
        p.expire(bucket, seconds + 5)
        count, _ = await p.execute()
    return count <= limit


async def spend_model_call() -> bool:
    """A daily ceiling, because anyone with the demo link can chat."""
    return await allow("models", config.DAILY_MODEL_BUDGET, 86400)


# ---- answer cache (vector search) ----
INDEX = "cache_idx"


async def ensure_index() -> None:
    try:
        await client().execute_command(
            "FT.CREATE", INDEX, "ON", "HASH", "PREFIX", "1", "cache:", "SCHEMA", "shop", "TAG",
            "v", "VECTOR", "HNSW", "6", "TYPE", "FLOAT32", "DIM", "512", "DISTANCE_METRIC", "COSINE")
    except ResponseError as error:
        if "exist" not in str(error).lower():
            raise


def _blob(vector: list[float]) -> bytes:
    return array.array("f", vector).tobytes()


async def cache_get(shop: str, vector: list[float]) -> dict | None:
    try:
        reply = await client().execute_command(
            "FT.SEARCH", INDEX, f"(@shop:{{{shop}}})=>[KNN 1 @v $q AS d]", "PARAMS", "2", "q", _blob(vector),
            "RETURN", "2", "answer", "d", "DIALECT", "2")
    except ResponseError:
        await ensure_index()
        return None
    if not reply or not reply[0]:
        return None
    fields = dict(zip(reply[2][::2], reply[2][1::2], strict=True))
    if float(fields["d"]) > config.CACHE_DISTANCE:
        return None
    return json.loads(fields["answer"])


async def cache_put(shop: str, vector: list[float], answer: dict) -> None:
    """Only for answers that came from help articles, never for anything about a person."""
    await ensure_index()
    key = f"cache:{shop}:{uuid.uuid4().hex}"
    await client().hset(key, mapping={"shop": shop, "v": _blob(vector), "answer": json.dumps(answer)})
    await client().expire(key, 3600)
