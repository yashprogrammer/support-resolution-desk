"""Orders: look, and propose a change. A change only happens after the customer confirms it."""
from mcp.server.mcpserver import Context, MCPServer

from desk import db, rules
from desk.rules import Refused, money
from desk.tools.common import caller, new_id, own_order, refusable

server = MCPServer("orders")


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


async def _propose(who, order: dict, kind: str, params: dict, summary: str, conn) -> dict:
    await conn.execute("UPDATE actions SET status='cancelled' WHERE conversation_id=%s AND order_id=%s AND status='proposed'",
                       (who.conversation, order["id"]))
    action_id = new_id("AC")
    await conn.execute("INSERT INTO actions (id, shop_id, customer_id, conversation_id, order_id, kind, params, summary) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                       (action_id, who.shop, who.customer, who.conversation, order["id"], kind, db.Jsonb(params), summary))
    return {"proposal": {"id": action_id, "kind": kind, "order_id": order["id"], "summary": summary},
            "next_step": "Nothing has changed yet. In your answer first say what you found (for example that the courier "
                         "reports the parcel lost), then ask the customer to check the card and press Confirm."}


async def _items(conn, order: dict, skus: list[str] | None) -> tuple[list[dict], int]:
    """The chosen items (all of them if none were named) and their value, refusing items already refunded."""
    wanted = [s.strip().upper() for s in skus or []] or [i["sku"] for i in order["items"]]
    chosen = [i for i in order["items"] if i["sku"] in wanted]
    if len(chosen) != len(set(wanted)):
        raise Refused(f"Those items are not all in order {order['id']}.")
    taken = await db.all_(conn, "SELECT a.params, a.kind FROM actions a LEFT JOIN refunds r ON r.action_id=a.id "
                                "WHERE a.order_id=%s AND (r.status IN ('pending_approval','approved','paid') "
                                "OR (a.kind IN ('return','exchange') AND a.status IN ('confirmed','awaiting_parcel','received','done')))", (order["id"],))
    used = {sku for row in taken for sku in row["params"].get("skus", [])}
    if used & {i["sku"] for i in chosen}:
        raise Refused("There is already a refund, return or exchange for that item.")
    return chosen, sum(i["price_cents"] * i["qty"] for i in chosen)


async def _shop(conn, shop_id: str) -> dict:
    return await db.one(conn, "SELECT * FROM shops WHERE id=%s", (shop_id,))


@server.tool()
@refusable
async def propose_cancel(order_id: str, ctx: Context) -> dict:
    """Offer to cancel an order that has not shipped. The money goes back to the customer."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        order = await own_order(conn, who, order_id)
        rules.require_processing(order, "status")
        return await _propose(who, order, "cancel", {"skus": [i["sku"] for i in order["items"]]},
                              f"Cancel order {order['id']} and refund {money(order['total_cents'])}.", conn)


@server.tool()
@refusable
async def propose_address_change(order_id: str, new_address: str, ctx: Context) -> dict:
    """Offer to send an order that has not shipped to another address."""
    who = caller(ctx)
    address = " ".join(new_address.split())[:200]
    async with db.shop(who.shop) as conn:
        order = await own_order(conn, who, order_id)
        rules.require_processing(order, "address")
        if len(address) < 10 or not any(c.isdigit() for c in address):
            raise Refused("That does not look like a full street address.")
        if "p.o. box" in address.lower() or "po box" in address.lower():
            raise Refused("We can't deliver to post office boxes.")
        return await _propose(who, order, "address", {"address": address}, f"Send order {order['id']} to: {address}", conn)


@server.tool()
@refusable
async def propose_refund(order_id: str, reason: str, ctx: Context, skus: list[str] | None = None) -> dict:
    """Offer a refund for damaged, broken, missing or lost items. Leave skus empty for the whole order."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        order = await own_order(conn, who, order_id)
        shop = await _shop(conn, who.shop)
        if order["status"] == "delivered":
            rules.require_in_window(order, shop["return_window_days"])
        elif order["status"] != "shipped":
            raise Refused("A refund needs a delivered or lost order. An order that has not shipped can be cancelled instead.")
        chosen, amount = await _items(conn, order, skus)
        note = "" if rules.refund_status(amount, shop["refund_limit_cents"]) == "approved" and order["status"] == "delivered" \
            else " A member of our team checks this one before it is paid."
        names = ", ".join(i["name"] for i in chosen)
        return await _propose(who, order, "refund", {"skus": [i["sku"] for i in chosen], "reason": reason[:300]},
                              f"Refund {money(amount)} for {names} (order {order['id']}).{note}", conn)


@server.tool()
@refusable
async def propose_return(order_id: str, reason: str, ctx: Context, skus: list[str] | None = None) -> dict:
    """Offer to take items back. The refund is paid after the warehouse receives the parcel."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        order = await own_order(conn, who, order_id)
        rules.require_in_window(order, (await _shop(conn, who.shop))["return_window_days"])
        chosen, amount = await _items(conn, order, skus)
        names = ", ".join(i["name"] for i in chosen)
        return await _propose(who, order, "return", {"skus": [i["sku"] for i in chosen], "reason": reason[:300]},
                              f"Return {names} from order {order['id']}. {money(amount)} is refunded after we receive the parcel.", conn)


@server.tool()
@refusable
async def propose_exchange(order_id: str, sku: str, new_sku: str, ctx: Context) -> dict:
    """Offer to swap an item for another size or colour at the same price."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        order = await own_order(conn, who, order_id)
        rules.require_in_window(order, (await _shop(conn, who.shop))["return_window_days"])
        chosen, _ = await _items(conn, order, [sku])
        old = await db.one(conn, "SELECT * FROM products WHERE sku=%s", (chosen[0]["sku"],))
        new = await db.one(conn, "SELECT * FROM products WHERE sku=%s", (new_sku.strip().upper(),))
        if not new or new["family"] != old["family"] or new["price_cents"] != old["price_cents"] or new["sku"] == old["sku"]:
            raise Refused("An exchange must be another size or colour of the same product at the same price.")
        if new["stock"] < chosen[0]["qty"]:
            raise Refused(f"{new['name']} is out of stock.")
        return await _propose(who, order, "exchange", {"skus": [old["sku"]], "new_sku": new["sku"], "qty": chosen[0]["qty"]},
                              f"Exchange {old['name']} for {new['name']} (order {order['id']}).", conn)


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
