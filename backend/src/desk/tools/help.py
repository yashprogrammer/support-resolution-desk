"""Search the shop's own help articles."""
from mcp.server.mcpserver import Context, MCPServer

from desk import llm
from desk.storage import db
from desk.tools.common import caller, refusable

server = MCPServer("help")


@server.tool()
@refusable
async def search_help(query: str, ctx: Context) -> dict:
    """Search this shop's help articles (returns, refunds, shipping, warranty, care, changes)."""
    who = caller(ctx)
    vector = (await llm.embed([query[:500]]))[0]
    async with db.shop(who.shop) as conn:
        rows = await db.all_(conn, "SELECT id, title, body FROM articles ORDER BY embedding <=> %s::vector LIMIT 3", (str(vector),))
    return {"articles": rows}
