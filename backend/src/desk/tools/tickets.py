"""Hand a case to a person."""
from mcp.server.mcpserver import Context, MCPServer

from desk.storage import db
from desk.tools.common import caller, new_id, refusable

server = MCPServer("tickets")


@server.tool()
@refusable
async def open_ticket(summary: str, ctx: Context) -> dict:
    """Open a ticket so a member of the support team follows up. Use when you cannot resolve the request."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        open_ = await db.one(conn, "SELECT id FROM tickets WHERE conversation_id=%s AND status IN ('open','taken')", (who.conversation,))
        if open_:
            return {"ticket_id": open_["id"], "note": "A ticket is already open for this chat."}
        ticket = new_id("TK")
        await conn.execute("INSERT INTO tickets (id, shop_id, customer_id, conversation_id, summary) VALUES (%s,%s,%s,%s,%s)",
                           (ticket, who.shop, who.customer, who.conversation, summary[:500]))
    return {"ticket_id": ticket}
