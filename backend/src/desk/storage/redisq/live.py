"""Live replies (Pub/Sub)."""
import json

from desk.storage.redisq.connection import client


def channel(shop: str, conversation: str) -> str:
    return f"live:{shop}:{conversation}"


async def publish(shop: str, conversation: str, event: dict) -> None:
    await client().publish(channel(shop, conversation), json.dumps(event, default=str))
