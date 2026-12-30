"""Money back: ask the refunds team's agent over A2A, then tell the customer what it decided."""
import logging

from desk import config
from desk.core import security
from desk.integrations import a2a, mcp_client
from desk.storage import db, events
from desk.worker.conversation import Chats

log = logging.getLogger("desk")


async def ask_refunds_team(chats: Chats, who, data: dict) -> None:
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
        await chats.say(who, result["refused"])
        return
    status, refund_id, amount = result["status"], result["refund_id"], result["amount"]
    await events.emit(who.shop, who.conversation, "approval", {"refund_id": refund_id, "status": status, "amount": amount})
    if status == "pending_approval":
        async with db.shop(who.shop) as conn:
            await conn.execute("UPDATE refunds SET a2a_task_id=%s, a2a_context_id=%s WHERE id=%s",
                               (answer["task_id"], answer["context_id"], refund_id))
        text = (f"Your refund of {amount} (reference {refund_id}) needs a check by someone on our team. "
                "I'll tell you here as soon as they decide.")
    elif status == "paid":
        text = f"Done: {amount} has been refunded to your card (reference {refund_id})."
    else:
        text = f"Our team did not approve the refund of {amount} (reference {refund_id}). Reply here if you want to talk to them."
    await chats.say(who, await confirm_by_mail(who, refund_id, text))


async def confirm_by_mail(who, refund_id: str, text: str) -> str:
    """Record the notice and email it. A mail problem never holds up the refund."""
    try:
        sent = await mcp_client.call("notify", who, "notify_refund", {"refund_id": refund_id})
    except Exception:
        log.warning("notify failed for %s", refund_id, exc_info=True)
        return text
    if not sent.get("emailed"):
        return text
    await events.emit(who.shop, who.conversation, "tool_call", {"server": "notify", "tool": "send_email", "args": {}})
    return f"{text} I've emailed you a confirmation."


async def on_refund_decision(chats: Chats, who, job) -> None:
    await ask_refunds_team(chats, who, {"action": "resume", "refund_id": job["payload"]["refund_id"]})


async def on_return_received(chats: Chats, who, job) -> None:
    await ask_refunds_team(chats, who, {"action": "open", "action_id": job["payload"]["action_id"]})
