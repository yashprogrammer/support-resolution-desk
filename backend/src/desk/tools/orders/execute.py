"""Carry out a confirmed change. Only the worker calls this."""
from mcp.server.mcpserver import Context

from desk.domain import rules
from desk.domain.rules import Refused
from desk.storage import db
from desk.tools.common import caller, new_id, own_order, refusable
from desk.tools.orders.server import server


@server.tool()
@refusable
async def execute_action(action_id: str, ctx: Context) -> dict:
    """For the worker only, never offered to a model: carry out a change the customer has confirmed."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        action = await db.one(conn, "SELECT * FROM actions WHERE id=%s AND customer_id=%s FOR UPDATE", (action_id, who.customer))
        if not action:
            raise Refused("There is no such request.")
        if action["result"] is not None:
            return action["result"]
        if action["status"] != "confirmed":
            raise Refused("The customer has not confirmed this.")
        order = await own_order(conn, who, action["order_id"], lock=True)
        kind, params, status = action["kind"], action["params"], "done"
        if kind == "cancel":
            rules.require_processing(order, "status")
            await conn.execute("UPDATE orders SET status='cancelled' WHERE id=%s", (order["id"],))
            result = {"ok": True, "message": f"Order {order['id']} is cancelled.", "needs_refund": True}
        elif kind == "address":
            rules.require_processing(order, "address")
            await conn.execute("UPDATE orders SET address=%s WHERE id=%s", (params["address"], order["id"]))
            result = {"ok": True, "message": f"Order {order['id']} will now go to {params['address']}."}
        elif kind == "return":
            status, label = "awaiting_parcel", new_id("RT")
            result = {"ok": True, "message": f"Your return label is {label}. Send the parcel back and we refund you when it arrives.", "label": label}
        elif kind == "exchange":
            taken = await conn.execute("UPDATE products SET stock=stock-%s WHERE sku=%s AND stock>=%s", (params["qty"], params["new_sku"], params["qty"]))
            if taken.rowcount != 1:
                raise Refused("That item has just gone out of stock.")
            ref = new_id("EX")
            result = {"ok": True, "message": f"Exchange {ref} is booked. We send the new item once the old one is on its way back.", "reference": ref}
        else:
            raise Refused("A refund is handled by the refunds team.")
        await conn.execute("UPDATE actions SET status=%s, result=%s WHERE id=%s", (status, db.Jsonb(result), action_id))
    return result
