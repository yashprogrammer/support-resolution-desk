"""Tell the customer about a refund outside the chat: a stored notice, and an email.

No model reaches these tools. The text comes from the refund's own record, and the address from the settings or the
customer's record, so nothing anyone types can decide who gets mail or what it says."""
import logging

from mcp.server.mcpserver import Context, MCPServer

from desk import config
from desk.domain.rules import Refused, money
from desk.integrations import resend_mail
from desk.storage import db
from desk.tools.common import caller, refusable

log = logging.getLogger("desk")
server = MCPServer("notify")

MESSAGES = {
    "pending_approval": ("Your refund is being checked", "Your refund of {amount} for order {order} needs a check by someone on our team. "
                                                         "We'll write again as soon as they decide."),
    "paid": ("Your refund has been sent", "We've refunded {amount} to your card for order {order}."),
    "rejected": ("About your refund request", "Our team did not approve the refund of {amount} for order {order}. "
                                              "Reply in the chat if you want to talk to them."),
}


def compose(refund: dict, name: str, shop: str) -> tuple[str, str]:
    subject, body = MESSAGES[refund["status"]]
    body = body.format(amount=money(refund["amount_cents"]), order=refund["order_id"])
    lines = [f"Hi {name.split()[0]},", "", body, "", f"Refund reference: {refund['id']}"]
    if refund["stripe_refund_id"]:
        lines.append(f"Payment reference: {refund['stripe_refund_id']}")
    lines += ["", f"{shop} support", "This is a demo shop: no real money moves."]
    return f"{subject} ({refund['order_id']})", "\n".join(lines)


@server.tool()
@refusable
async def notify_refund(refund_id: str, ctx: Context) -> dict:
    """For the worker only: record and email where a refund stands."""
    who = caller(ctx)
    async with db.shop(who.shop) as conn:
        refund = await db.one(conn, "SELECT * FROM refunds WHERE id=%s AND customer_id=%s", (refund_id, who.customer))
        if not refund or refund["status"] not in MESSAGES:
            raise Refused("There is nothing to tell the customer yet.")
        customer = await db.one(conn, "SELECT name, email FROM customers WHERE id=%s", (who.customer,))
        shop = (await db.one(conn, "SELECT name FROM shops WHERE id=%s", (who.shop,)))["name"]
        sent_today = (await db.one(conn, "SELECT count(*) AS n FROM notifications WHERE email_status='sent' "
                                         "AND created_at > now() - interval '1 day'"))["n"]
    subject, text = compose(refund, customer["name"], shop)
    to = config.MAIL_TO or customer["email"]
    status, mail_id = "off", None
    if config.MAIL_MODE != "off":
        if sent_today >= config.MAIL_DAILY_LIMIT:
            status = "daily limit reached"
        else:
            try:
                mail_id = await resend_mail.send(to, subject, text, f"desk-{refund['id']}-{refund['status']}")
                status = "sent"
            except Exception:
                log.warning("mail for %s was not sent", refund_id, exc_info=True)
                status = "failed"
    async with db.shop(who.shop) as conn:
        await conn.execute("INSERT INTO notifications (shop_id, customer_id, text, email_status, email_id) VALUES (%s,%s,%s,%s,%s)",
                           (who.shop, who.customer, subject, status, mail_id))
    return {"emailed": status == "sent", "status": status}
