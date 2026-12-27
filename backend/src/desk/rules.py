"""The rules of the shop. No model is involved here, and nothing a customer types changes them."""
from datetime import UTC, datetime, timedelta


class Refused(Exception):
    """The request breaks a rule. The message is safe to show to the customer."""


def money(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def require_processing(order: dict, what: str) -> None:
    if order["status"] == "cancelled":
        raise Refused(f"Order {order['id']} is already cancelled.")
    if order["status"] != "processing":
        raise Refused(f"Order {order['id']} has already left the warehouse, so its {what} can no longer be changed.")


def require_in_window(order: dict, window_days: int, now: datetime | None = None) -> None:
    if order["status"] != "delivered" or order["delivered_at"] is None:
        raise Refused(f"Order {order['id']} has not been delivered yet.")
    if (now or datetime.now(UTC)) - order["delivered_at"] > timedelta(days=window_days):
        raise Refused(f"Order {order['id']} was delivered more than {window_days} days ago, so the return window is closed.")


def refund_status(amount_cents: int, limit_cents: int) -> str:
    return "approved" if amount_cents <= limit_cents else "pending_approval"


def check_amount(amount_cents: int, order_total: int, already: int) -> None:
    if amount_cents <= 0:
        raise Refused("There is nothing to refund.")
    if already + amount_cents > order_total:
        raise Refused("That would refund more than was paid for this order.")
