"""Money. This server trusts no agent: it reads the confirmed request and the approval from PostgreSQL itself."""
import asyncio

from mcp.server.mcpserver import Context, MCPServer

from desk import config, db, rules
from desk.rules import Refused, money
from desk.tools.common import caller, new_id, own_order, refusable

server = MCPServer("payments")
READY = {"refund": "confirmed", "cancel": "done", "return": "received"}


def public(refund: dict) -> dict:
    return {"refund_id": refund["id"], "status": refund["status"], "amount": money(refund["amount_cents"]),
            "order_id": refund["order_id"], "decided_by": refund["decided_by"]}


@server.tool()
@refusable
async def open_refund(action_id: str, ctx: Context) -> dict:
    """Create the refund for a request the customer confirmed. The amount and approval come from the shop's records."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        action = await db.one(conn, "SELECT * FROM actions WHERE id=%s AND customer_id=%s FOR UPDATE", (action_id, who.customer))
        if not action or action["kind"] not in READY:
            raise Refused("There is no request that allows a refund.")
        existing = await db.one(conn, "SELECT * FROM refunds WHERE action_id=%s", (action_id,))
        if existing:
            return public(existing)
        if action["status"] != READY[action["kind"]]:
            raise Refused("This request is not ready for a refund.")
        order = await own_order(conn, who, action["order_id"], lock=True)
        shop = await db.one(conn, "SELECT * FROM shops WHERE id=%s", (who.shop,))
        skus = action["params"].get("skus", [])
        amount = sum(i["price_cents"] * i["qty"] for i in order["items"] if i["sku"] in skus)
        already = (await db.one(conn, "SELECT coalesce(sum(amount_cents),0) AS s FROM refunds WHERE order_id=%s AND status<>'rejected'", (order["id"],)))["s"]
        rules.check_amount(amount, order["total_cents"], already)
        status = rules.refund_status(amount, shop["refund_limit_cents"])
        if action["kind"] == "refund" and order["status"] != "delivered":
            status = "pending_approval"             # "it never came" is always checked by a person
        refund_id = new_id("RF")
        row = await db.one(conn, "INSERT INTO refunds (id, shop_id, customer_id, conversation_id, order_id, action_id, amount_cents, reason, status, decided_by) "
                                 "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                           (refund_id, who.shop, who.customer, action["conversation_id"], order["id"], action_id, amount,
                            action["params"].get("reason") or action["kind"], status, "shop rules" if status == "approved" else None))
    return public(row)


def _shipping(address: str) -> dict:
    parts = [p.strip() for p in address.split(",")] + ["", ""]
    state, _, postal = parts[2].partition(" ")
    return {"name": "Demo Customer", "address": {"line1": parts[0], "city": parts[1], "state": state, "postal_code": postal, "country": "US"}}


def _stripe_refund(order: dict, refund: dict) -> tuple[str, str]:
    import stripe
    client = stripe.StripeClient(config.STRIPE_SECRET_KEY, max_network_retries=2)
    intent = order["payment_intent"]
    if not intent:
        # The demo's orders were never really paid, so take the test payment now, once.
        charge = client.v1.payment_intents.create(
            {"amount": order["total_cents"], "currency": "usd", "payment_method": "pm_card_visa", "confirm": True,
             "off_session": True, "automatic_payment_methods": {"enabled": True, "allow_redirects": "never"},
             # Indian Stripe accounts must describe foreign-currency sales and name the buyer
             "description": f"Demo order {order['id']} (test)", "shipping": _shipping(order["address"]),
             "metadata": {"order": order["id"]}},
            {"idempotency_key": f"charge-{order['id']}-{order['placed_at'].timestamp():.0f}"})
        if charge.status != "succeeded":
            raise RuntimeError(f"the test payment for {order['id']} is {charge.status}")
        intent = charge.id
    made = client.v1.refunds.create({"payment_intent": intent, "amount": refund["amount_cents"], "metadata": {"refund": refund["id"]}},
                                    {"idempotency_key": refund["id"]})
    return intent, made.id


@server.tool()
@refusable
async def pay_refund(refund_id: str, ctx: Context) -> dict:
    """Pay an approved refund. Safe to repeat: it is paid once."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        refund = await db.one(conn, "SELECT * FROM refunds WHERE id=%s AND customer_id=%s FOR UPDATE", (refund_id, who.customer))
        if not refund:
            raise Refused("There is no such refund.")
        if refund["status"] == "paid":
            return public(refund)
        if refund["status"] != "approved":
            raise Refused(f"This refund is {refund['status'].replace('_', ' ')}, so it cannot be paid.")
        order = await db.one(conn, "SELECT * FROM orders WHERE id=%s FOR UPDATE", (refund["order_id"],))
        if config.PAYMENTS_MODE == "stripe":
            intent, stripe_id = await asyncio.to_thread(_stripe_refund, order, refund)
            await conn.execute("UPDATE orders SET payment_intent=%s WHERE id=%s", (intent, order["id"]))
        else:
            stripe_id = f"re_fake_{refund['id']}"
        row = await db.one(conn, "UPDATE refunds SET status='paid', stripe_refund_id=%s, paid_at=now() WHERE id=%s RETURNING *", (stripe_id, refund_id))
        await conn.execute("UPDATE actions SET status='done' WHERE id=%s AND kind IN ('refund','return')", (refund["action_id"],))
    return public(row)


@server.tool()
@refusable
async def get_refund(refund_id: str, ctx: Context) -> dict:
    """Look up the state of a refund."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        refund = await db.one(conn, "SELECT * FROM refunds WHERE id=%s AND customer_id=%s", (refund_id, who.customer))
        if not refund:
            raise Refused("There is no such refund.")
    return public(refund)
