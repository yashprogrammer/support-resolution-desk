import functools
import uuid

from mcp.server.mcpserver import Context

from desk.core import security
from desk.domain.rules import Refused
from desk.storage import db


def caller(ctx: Context) -> security.Identity:
    """The customer comes from the signed header, never from a tool argument."""
    return security.read((ctx.headers or {}).get("x-desk-context", ""))


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


def refusable(fn):
    """A broken rule is a normal answer the agent can explain, not a crash."""
    @functools.wraps(fn)
    async def wrapped(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except Refused as no:
            return {"refused": str(no)}
    return wrapped


async def own_order(conn, who: security.Identity, order_id: str, lock: bool = False) -> dict:
    row = await db.one(conn, "SELECT * FROM orders WHERE id=%s AND customer_id=%s" + (" FOR UPDATE" if lock else ""),
                       (order_id.strip().upper(), who.customer))
    if not row:
        raise Refused(f"I can't find order {order_id} on your account.")
    row["items"] = await db.all_(conn, "SELECT sku, name, qty, price_cents FROM order_items WHERE order_id=%s ORDER BY id", (row["id"],))
    return row
