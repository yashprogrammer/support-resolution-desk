"""Rate limits and the daily ceiling on model calls."""
import time

from desk import config
from desk.storage.redisq.connection import client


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
