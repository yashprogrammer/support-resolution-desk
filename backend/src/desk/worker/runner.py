"""The queue loop: claim a job, hold the chat's lock, run its handler, retry or give up."""
import asyncio
import contextlib
import logging
import os
import socket
import time

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from desk import config
from desk.agents import support
from desk.core import security
from desk.integrations import mcp_client
from desk.storage import db, events, jobs, redisq
from desk.worker.conversation import Chats
from desk.worker.handlers import HANDLERS

log = logging.getLogger("desk")
MAX_ATTEMPTS = 3


class Worker:
    def __init__(self):
        self.name = f"{socket.gethostname()}-{os.getpid()}"
        self.chats = None
        self._pool = None

    async def start(self) -> None:
        self._pool = AsyncConnectionPool(config.DATABASE_URL, min_size=1, max_size=4, open=False, check=AsyncConnectionPool.check_connection,
                                         kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
        await self._pool.open(wait=True, timeout=60)
        await self._wait_for_data()
        self.chats = Chats(support.build(AsyncPostgresSaver(self._pool)))
        await redisq.ensure_group()

    async def _wait_for_data(self) -> None:
        """The API creates and fills the tables when it starts."""
        for _ in range(150):
            with contextlib.suppress(Exception):
                async with db.admin() as conn:
                    if await db.one(conn, "SELECT 1 FROM shops, (SELECT to_regclass('checkpoint_writes') AS t) c WHERE c.t IS NOT NULL LIMIT 1"):
                        return
            await asyncio.sleep(2)
        raise RuntimeError("the database was never set up")

    async def stop(self) -> None:
        await self._pool.close()

    # ---- the loop ----
    async def handle(self, entry: str, fields: dict) -> None:
        shop, job_id = fields["shop"], fields["job"]
        async with db.shop(shop) as conn:
            job = await db.one(conn, "SELECT * FROM jobs WHERE id=%s", (job_id,))
        if not job or job["status"] != "queued":
            await redisq.ack(entry)
            return
        conversation = job["conversation_id"]
        token = await redisq.lock(shop, conversation)
        if not token:                                       # another worker has this chat: try again shortly
            await asyncio.sleep(0.5)
            await redisq.push(job_id, shop)
            await redisq.ack(entry)
            return
        who = security.Identity(shop, job["customer_id"], conversation)
        keeper = asyncio.create_task(self._keep(shop, conversation, token, job_id))
        try:
            async with db.shop(shop) as conn:               # read again now that we hold the chat
                job = await db.one(conn, "UPDATE jobs SET attempts=attempts+1, updated_at=now() WHERE id=%s AND status='queued' RETURNING *", (job_id,))
            if job:
                await HANDLERS[job["kind"]](self.chats, who, job)
                await self._finish(shop, job_id, "done")
                await events.emit(shop, conversation, "done", {"job": job_id})
            await redisq.ack(entry)
        except Exception:
            log.exception("job %s failed", job_id)
            if job and job["attempts"] >= MAX_ATTEMPTS:
                await self._give_up(who, job)
                await redisq.ack(entry)
            # otherwise it stays unfinished, and is claimed again after a short while
        finally:
            keeper.cancel()
            await redisq.unlock(shop, conversation, token)

    async def _keep(self, shop, conversation, token, job_id) -> None:
        while True:
            await asyncio.sleep(10)
            with contextlib.suppress(Exception):
                await redisq.extend(shop, conversation, token)
                async with db.shop(shop) as conn:
                    await conn.execute("UPDATE jobs SET updated_at=now() WHERE id=%s", (job_id,))

    async def _finish(self, shop: str, job_id: str, status: str) -> None:
        async with db.shop(shop) as conn:
            await conn.execute("UPDATE jobs SET status=%s, updated_at=now() WHERE id=%s", (status, job_id))

    async def _give_up(self, who, job) -> None:
        await self._finish(who.shop, job["id"], "failed")
        with contextlib.suppress(Exception):
            ticket = await mcp_client.call("tickets", who, "open_ticket", {"summary": f"Automatic handling failed ({job['kind']}, {job['id']})."})
            await events.emit(who.shop, who.conversation, "assistant_message", {
                "text": f"Something went wrong on our side, so I passed this to a person (ticket {ticket.get('ticket_id', 'open')}).", "sources": []})
        await events.emit(who.shop, who.conversation, "done", {"job": job["id"]})

    async def run_once(self, block_ms: int = 2000, idle_ms: int = 30000) -> bool:
        got = await redisq.pull(self.name, idle_ms=idle_ms, block_ms=block_ms)
        if not got:
            return False
        await self.handle(*got)
        return True

    async def run(self) -> None:
        await self.start()
        log.info("worker %s ready", self.name)
        last_relay = 0.0
        while True:
            try:
                if time.monotonic() - last_relay > 10:
                    last_relay = time.monotonic()
                    if await redisq.allow("relay", 1, 8):
                        await jobs.relay()
                await self.run_once()
                # ECS and docker health checks look at this file
                with open("/tmp/worker-alive", "w") as beat:  # noqa: S108
                    beat.write(str(time.time()))
            except Exception:
                log.exception("worker loop")
                await asyncio.sleep(2)
