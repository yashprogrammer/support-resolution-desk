"""Stripe, in test mode only (the key is checked before it ever reaches AWS)."""
from desk import config


def _shipping(address: str) -> dict:
    parts = [p.strip() for p in address.split(",")] + ["", ""]
    state, _, postal = parts[2].partition(" ")
    return {"name": "Demo Customer", "address": {"line1": parts[0], "city": parts[1], "state": state, "postal_code": postal, "country": "US"}}


def refund(order: dict, refund: dict) -> tuple[str, str, str]:
    """Refund part of an order. Returns (payment intent, Stripe refund id, Stripe's status)."""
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
    return intent, made.id, made.status
