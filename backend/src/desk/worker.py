"""Take jobs from the queue, one chat at a time.  `python -m desk.worker`"""
import asyncio
import contextlib
import logging
import os
import socket
import time

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from desk import a2a, config, db, events, guard, jobs, mcp_client, redisq, security, trace
from desk.agents import graph as agent_graph
from desk.rules import money

log = logging.getLogger("desk")
MAX_ATTEMPTS = 3


class Worker:
    def __init__(self):
        self.name = f"{socket.gethostname()}-{os.getpid()}"
        self.graph = None
        self._pool = None

    async def start(self) -> None:
        self._pool = AsyncConnectionPool(config.DATABASE_URL, min_size=1, max_size=4, open=False, check=AsyncConnectionPool.check_connection,
                                         kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
        await self._pool.open(wait=True, timeout=60)
        await self._wait_for_data()
        self.graph = agent_graph.build(AsyncPostgresSaver(self._pool))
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

    def _config(self, who: security.Identity) -> dict:
        base = trace.config_for(who.conversation, who.shop)
        return {**base, "recursion_limit": 30, "configurable": {
            "thread_id": f"{who.shop}:{who.conversation}", "shop": who.shop, "customer": who.customer, "conversation": who.conversation}}

    async def say(self, who: security.Identity, text: str) -> None:
        """A message the code wrote (exact amounts, no model): show it, and let the agent remember it."""
        await self.graph.aupdate_state(self._config(who), {"messages": [AIMessage(text)]}, as_node="reply")
        await events.emit(who.shop, who.conversation, "assistant_message", {"text": text, "sources": []})

    # ---- the four kinds of job ----
    async def on_message(self, who, job) -> None:
        cfg = self._config(who)
        text, message_id = job["payload"]["text"], job["id"]
        state = await self.graph.aget_state(cfg)
        seen = any(m.id == message_id for m in state.values.get("messages", []))
        if seen:                                            # a dead worker started this: carry on from its checkpoint
            if state.next:
                await self.graph.ainvoke(None, cfg)
            return
        if reason := await guard.check(text):
            await events.emit(who.shop, who.conversation, "guard", {"blocked": True, "where": "message", "reason": reason})
            await events.emit(who.shop, who.conversation, "assistant_message",
                              {"text": "I can't help with that. I can answer questions about your orders and this shop's rules.", "sources": []})
            return
        await self.graph.ainvoke({"messages": [HumanMessage(guard.redact(text), id=message_id)]}, cfg)

    async def on_confirm(self, who, job) -> None:
        async with db.shop(who.shop) as conn:
            action = await db.one(conn, "SELECT * FROM actions WHERE id=%s", (job["payload"]["action_id"],))
        if action["kind"] == "refund":
            await self.refund(who, {"action": "open", "action_id": action["id"]})
            return
        await events.emit(who.shop, who.conversation, "tool_call", {"server": "orders", "tool": "execute_action", "args": {"action_id": action["id"]}})
        result = await mcp_client.call("orders", who, "execute_action", {"action_id": action["id"]})
        if "error" in result:
            raise RuntimeError(result["error"])
        if "refused" in result:
            async with db.shop(who.shop) as conn:
                await conn.execute("UPDATE actions SET status='failed' WHERE id=%s", (action["id"],))
            await events.emit(who.shop, who.conversation, "action_update", {"id": action["id"], "status": "failed"})
            await self.say(who, result["refused"])
            return
        await events.emit(who.shop, who.conversation, "action_update", {"id": action["id"], "status": "done"})
        await self.say(who, result["message"])
        if result.get("needs_refund"):
            await self.refund(who, {"action": "open", "action_id": action["id"]})

    async def on_refund_decision(self, who, job) -> None:
        await self.refund(who, {"action": "resume", "refund_id": job["payload"]["refund_id"]})

    async def on_return_received(self, who, job) -> None:
        await self.refund(who, {"action": "open", "action_id": job["payload"]["action_id"]})

    async def refund(self, who, data: dict) -> None:
        """Ask the refunds team's agent, over A2A."""
        task_id = context_id = None
        if data["action"] == "resume":
            async with db.shop(who.shop) as conn:
                row = await db.one(conn, "SELECT a2a_task_id, a2a_context_id FROM refunds WHERE id=%s", (data["refund_id"],))
            task_id, context_id = row["a2a_task_id"], row["a2a_context_id"]
        await events.emit(who.shop, who.conversation, "a2a", {"agent": "refunds", "state": "sent", "detail": data["action"]})
        kwargs = {"metadata": {"token": security.sign(who)}}
        try:
            answer = await a2a.call(config.REFUND_AGENT_URL, config.REFUND_AGENT_KEY, data, "Handle this refund.",
                                    task_id=task_id, context_id=context_id, **kwargs)
        except Exception:
            if not task_id:
                raise
            log.warning("could not resume task %s, starting a new one", task_id, exc_info=True)
            answer = await a2a.call(config.REFUND_AGENT_URL, config.REFUND_AGENT_KEY, data, "Handle this refund.", **kwargs)
        for step in answer["data"].get("steps", []):
            await events.emit(who.shop, who.conversation, "tool_call", {"server": "payments", "tool": step["tool"], "args": {}})
            await events.emit(who.shop, who.conversation, "tool_result", {"tool": step["tool"], "summary": str(step["result"])[:200]})
        await events.emit(who.shop, who.conversation, "a2a", {"agent": "refunds", "state": answer["state"], "detail": answer["data"].get("status", "")})
        result = answer["data"]
        if answer["state"] == "failed":
            raise RuntimeError("the refunds agent could not finish")
        if "refused" in result:
            await self.say(who, result["refused"])
            return
        status, refund_id, amount = result["status"], result["refund_id"], result["amount"]
        await events.emit(who.shop, who.conversation, "approval", {"refund_id": refund_id, "status": status, "amount": amount})
        if status == "pending_approval":
            async with db.shop(who.shop) as conn:
                await conn.execute("UPDATE refunds SET a2a_task_id=%s, a2a_context_id=%s WHERE id=%s",
                                   (answer["task_id"], answer["context_id"], refund_id))
            await self.say(who, f"Your refund of {amount} (reference {refund_id}) needs a check by someone on our team. "
                                "I'll tell you here as soon as they decide.")
            return
        text = (f"Done: {amount} has been refunded to your card (reference {refund_id})." if status == "paid"
                else f"Our team did not approve the refund of {amount} (reference {refund_id}). Reply here if you want to talk to them.")
        await mcp_client.call("notify", who, "notify_customer", {"text": text})
        await self.say(who, text)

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
                await getattr(self, f"on_{job['kind']}")(who, job)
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


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for noisy in ("httpx", "httpx2", "LiteLLM", "a2a", "mcp", "google_adk"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    asyncio.run(Worker().run())
