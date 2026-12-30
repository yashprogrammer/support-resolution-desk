"""Everything that happens in a chat: saved in PostgreSQL first, then sent live through Redis."""
import logging

from desk.storage import db, redisq

log = logging.getLogger("desk")


async def emit(shop: str, conversation: str, type_: str, data: dict) -> dict:
    async with db.shop(shop) as conn:
        row = await db.one(conn, "INSERT INTO events (shop_id, conversation_id, type, data) VALUES (%s,%s,%s,%s) "
                                 "RETURNING id, type, data, created_at", (shop, conversation, type_, db.Jsonb(data)))
    try:
        await redisq.publish(shop, conversation, row)
    except Exception:                       # the event is safe in PostgreSQL; the browser will ask again
        log.warning("live publish failed", exc_info=True)
    return row


async def history(shop: str, conversation: str, after: int = 0) -> list[dict]:
    async with db.shop(shop) as conn:
        return await db.all_(conn, "SELECT id, type, data, created_at FROM events WHERE conversation_id=%s AND id>%s ORDER BY id",
                             (conversation, after))
