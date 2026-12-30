"""The job queue (Streams)."""
from redis.exceptions import ResponseError

from desk import config
from desk.storage.redisq.connection import client

STREAM, GROUP = config.env("QUEUE_STREAM", "desk:jobs"), "workers"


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
