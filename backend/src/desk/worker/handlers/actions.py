"""The customer pressed Confirm."""
from desk.integrations import mcp_client
from desk.storage import db, events
from desk.worker.conversation import Chats
from desk.worker.handlers.refunds import ask_refunds_team


async def on_confirm(chats: Chats, who, job) -> None:
    async with db.shop(who.shop) as conn:
        action = await db.one(conn, "SELECT * FROM actions WHERE id=%s", (job["payload"]["action_id"],))
    if action["kind"] == "refund":
        await ask_refunds_team(chats, who, {"action": "open", "action_id": action["id"]})
        return
    await events.emit(who.shop, who.conversation, "tool_call", {"server": "orders", "tool": "execute_action", "args": {"action_id": action["id"]}})
    result = await mcp_client.call("orders", who, "execute_action", {"action_id": action["id"]})
    if "error" in result:
        raise RuntimeError(result["error"])
    if "refused" in result:
        async with db.shop(who.shop) as conn:
            await conn.execute("UPDATE actions SET status='failed' WHERE id=%s", (action["id"],))
        await events.emit(who.shop, who.conversation, "action_update", {"id": action["id"], "status": "failed"})
        await chats.say(who, result["refused"])
        return
    await events.emit(who.shop, who.conversation, "action_update", {"id": action["id"], "status": "done"})
    await chats.say(who, result["message"])
    if result.get("needs_refund"):
        await ask_refunds_team(chats, who, {"action": "open", "action_id": action["id"]})
