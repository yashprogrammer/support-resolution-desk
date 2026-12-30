"""Offers of a change. Nothing happens until the customer confirms."""
from mcp.server.mcpserver import Context

from desk.domain import rules
from desk.domain.rules import Refused, money
from desk.storage import db
from desk.tools.common import caller, new_id, own_order, refusable
from desk.tools.orders.server import server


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
