"""A very small shop: its data and its three MCP servers. Lessons 05 and 06 use it.

Money is safe here for the same reason as in the project: the rules are plain code in the server, not words in a prompt.
"""
import os
import uuid

import httpx
from mcp.server.mcpserver import MCPServer

import wire

LIMIT = 100                                            # dollars: above this, a person decides
ORDERS = {
    "NW-1002": {"item": "Trail boots", "price": 129, "status": "on the way"},
    "NW-1003": {"item": "Steel water bottles", "price": 56, "status": "delivered"},
    "NW-1004": {"item": "Two-person tent", "price": 249, "status": "delivered"},
}
REFUNDS: dict[str, dict] = {}

orders = MCPServer("orders")
payments = MCPServer("payments")
mail = MCPServer("mail")


@orders.tool()
def list_orders() -> dict:
    """All of the customer's orders."""
    return ORDERS


@orders.tool()
def get_order(order_id: str) -> dict:
    """One order: item, price in dollars and where it is."""
    return ORDERS.get(order_id, {"error": "no such order"})


@payments.tool()
def open_refund(order_id: str) -> dict:
    """Open a refund for one order. Small ones are approved at once; large ones wait for a person."""
    order = ORDERS.get(order_id)
    if not order or order["status"] != "delivered":
        return {"refused": "Only delivered orders can be refunded."}
    for refund in REFUNDS.values():
        if refund["order_id"] == order_id:
            return refund                              # asking twice does not make two refunds
    refund_id = "RF-" + uuid.uuid4().hex[:6].upper()
    status = "approved" if order["price"] <= LIMIT else "needs_approval"
    REFUNDS[refund_id] = {"refund_id": refund_id, "order_id": order_id, "amount": order["price"], "status": status}
    return REFUNDS[refund_id]


@payments.tool()
def get_refund(refund_id: str) -> dict:
    """Look up a refund."""
    return REFUNDS.get(refund_id, {"error": "no such refund"})


@payments.tool()
def pay_refund(refund_id: str) -> dict:
    """Pay an approved refund."""
    refund = REFUNDS.get(refund_id)
    if not refund:
        return {"error": "no such refund"}
    if refund["status"] == "paid":
        return refund
    if refund["status"] != "approved":                 # the rule. No prompt can talk it round
        return {"refused": f"This refund is {refund['status']}. A person has to approve it first."}
    refund.update(status="paid", paid_with=_pay(refund))
    return refund


def approve(refund_id: str, by: str) -> None:
    """A person's decision. It is NOT a tool, so no agent can call it."""
    REFUNDS[refund_id].update(status="approved", approved_by=by)


def _pay(refund: dict) -> str:
    """A real Stripe TEST refund when a test key is set; otherwise a pretend one."""
    key = os.getenv("STRIPE_SECRET_KEY", "")
    if not key.startswith("sk_test_"):
        return "pretend (no Stripe test key)"
    import stripe
    client = stripe.StripeClient(key)
    charge = client.v1.payment_intents.create({                     # our pretend order was never paid, so pay it first
        "amount": refund["amount"] * 100, "currency": "usd", "payment_method": "pm_card_visa", "confirm": True, "off_session": True,
        "automatic_payment_methods": {"enabled": True, "allow_redirects": "never"},
        "description": f"Lesson order {refund['order_id']} (test)",   # some countries' accounts require this and an address
        "shipping": {"name": "Demo Customer", "address": {"line1": "500 Maple Avenue", "city": "Austin", "state": "TX",
                                                          "postal_code": "78702", "country": "US"}}})
    if charge.status != "succeeded":
        raise RuntimeError(f"the test payment is {charge.status}")
    made = client.v1.refunds.create({"payment_intent": charge.id}, {"idempotency_key": refund["refund_id"]})
    return f"Stripe test refund {made.id} ({made.status})"


@mail.tool()
def send_update(refund_id: str) -> dict:
    """Email the customer about a refund. The words and the address come from our code, never from a model."""
    refund = REFUNDS[refund_id]
    words = {"needs_approval": "is being checked by our team", "approved": "is approved", "paid": "has been paid"}[refund["status"]]
    key, to = os.getenv("RESEND_API_KEY"), os.getenv("MAIL_TO")
    if not (key and to):
        return {"email": "pretend (no Resend key and address in .env)"}
    reply = httpx.post("https://api.resend.com/emails", timeout=15, headers={"authorization": f"Bearer {key}"},
                       json={"from": os.getenv("MAIL_FROM", "onboarding@resend.dev"), "to": [to],
                             "subject": f"Your refund {refund_id}",
                             "text": f"Your refund of ${refund['amount']} for order {refund['order_id']} {words}."})
    return {"email": "sent" if reply.status_code < 300 else f"not sent (Resend answered {reply.status_code})"}


def start_servers() -> dict:
    """Run the three servers, each on its own address."""
    urls = {}
    for server in (orders, payments, mail):
        port = wire.free_port()
        urls[server.name] = wire.start(server.streamable_http_app(stateless_http=True, json_response=True), port) + "/mcp"
    return urls
