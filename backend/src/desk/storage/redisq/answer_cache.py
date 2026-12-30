"""The answer cache: a vector search over earlier answers to policy questions."""
import array
import json
import uuid

from redis.exceptions import ResponseError

from desk import config
from desk.storage.redisq.connection import client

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


async def cache_clear() -> None:
    """After the help articles change, old answers must go."""
    async for key in client().scan_iter("cache:*"):
        await client().delete(key)
