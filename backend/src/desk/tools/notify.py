"""Messages to the customer outside the chat. The demo stores them; it sends no real email."""
from mcp.server.mcpserver import Context, MCPServer

from desk import db
from desk.tools.common import caller, refusable

server = MCPServer("notify")


@server.tool()
@refusable
async def notify_customer(text: str, ctx: Context) -> dict:
    """For the worker only: record a notification for the signed-in customer."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        await conn.execute("INSERT INTO notifications (shop_id, customer_id, text) VALUES (%s,%s,%s)", (who.shop, who.customer, text[:500]))
    return {"sent": True}
