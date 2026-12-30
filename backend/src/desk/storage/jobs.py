"""Put work on the queue. PostgreSQL first, then Redis: if Redis loses it, the relay finds it again."""
import logging
import uuid

from desk.storage import db, redisq

log = logging.getLogger("desk")


async def add(shop: str, conversation: str, customer: str, kind: str, payload: dict, job_id: str | None = None) -> str:
    job_id = job_id or f"JB-{uuid.uuid4().hex[:12]}"
    async with db.shop(shop) as conn:
        made = await conn.execute(
            "INSERT INTO jobs (id, shop_id, conversation_id, customer_id, kind, payload) VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
            (job_id, shop, conversation, customer, kind, db.Jsonb(payload)))
    if made.rowcount:
        try:
            await redisq.push(job_id, shop)
        except Exception:
            log.warning("queue unavailable; the relay will retry", exc_info=True)
    return job_id


async def relay(older_than_seconds: int = 45) -> int:
    """Re-queue work that never finished."""
    async with db.admin() as conn:
        rows = await db.all_(conn, "UPDATE jobs SET updated_at=now() WHERE id IN (SELECT id FROM jobs WHERE status='queued' "
                                   "AND updated_at < now() - make_interval(secs => %s) ORDER BY enqueued_at LIMIT 50 FOR UPDATE SKIP LOCKED) "
                                   "RETURNING id, shop_id", (older_than_seconds,))
    for row in rows:
        await redisq.push(row["id"], row["shop_id"])
    return len(rows)
