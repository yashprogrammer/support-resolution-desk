"""Read-only tools."""
from mcp.server.mcpserver import Context

from desk.domain.rules import Refused, money
from desk.storage import db
from desk.tools.common import caller, own_order, refusable
from desk.tools.orders.server import server


def public(order: dict) -> dict:
    return {"order_id": order["id"], "status": order["status"], "total": money(order["total_cents"]),
            "placed": order["placed_at"].date().isoformat(),
            "delivered": order["delivered_at"].date().isoformat() if order["delivered_at"] else None,
            "address": order["address"], "tracking_no": order["tracking_no"],
            "items": [{"sku": i["sku"], "name": i["name"], "qty": i["qty"], "price": money(i["price_cents"])} for i in order.get("items", [])]}


@server.tool()
@refusable
async def list_orders(ctx: Context) -> dict:
    """List the signed-in customer's orders with their items."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        ids = await db.all_(conn, "SELECT id FROM orders WHERE customer_id=%s ORDER BY placed_at DESC", (who.customer,))
        return {"orders": [public(await own_order(conn, who, r["id"])) for r in ids]}


@server.tool()
@refusable
async def get_order(order_id: str, ctx: Context) -> dict:
    """Get one order of the signed-in customer."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        return public(await own_order(conn, who, order_id))


@server.tool()
@refusable
async def exchange_options(order_id: str, sku: str, ctx: Context) -> dict:
    """Other sizes or colours, at the same price and in stock, that an item can be exchanged for."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        order = await own_order(conn, who, order_id)
        if sku not in [i["sku"] for i in order["items"]]:
            raise Refused(f"{sku} is not in order {order['id']}.")
        rows = await db.all_(conn, "SELECT p.sku, p.name FROM products p JOIN products old ON old.family=p.family AND old.price_cents=p.price_cents "
                                   "WHERE old.sku=%s AND p.sku<>%s AND p.stock>0 ORDER BY p.sku", (sku, sku))
    return {"options": rows}
