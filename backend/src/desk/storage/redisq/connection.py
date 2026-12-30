"""One shared Valkey client."""
import functools

import redis.asyncio as redis

from desk import config


@functools.cache
def client() -> redis.Redis:
    return redis.from_url(config.REDIS_URL, decode_responses=True, health_check_interval=30, socket_timeout=30)
