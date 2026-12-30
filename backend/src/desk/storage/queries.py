"""The bigger reads behind the two screens. Each runs inside one shop's transaction."""
from desk.storage import db


async def orders_of(conn, customer: str) -> dict:
    rows = await db.all_(conn, "SELECT id, status, total_cents, address, placed_at, delivered_at FROM orders WHERE customer_id=%s ORDER BY id", (customer,))
    for row in rows:
        row["items"] = await db.all_(conn, "SELECT sku, name, qty, price_cents FROM order_items WHERE order_id=%s ORDER BY id", (row["id"],))
        row["refunds"] = await db.all_(conn, "SELECT id, amount_cents, status, stripe_status, stripe_refund_id, paid_at FROM refunds "
                                             "WHERE order_id=%s ORDER BY created_at", (row["id"],))
    notes = await db.all_(conn, "SELECT text, created_at FROM notifications WHERE customer_id=%s ORDER BY id DESC LIMIT 5", (customer,))
    return {"orders": rows, "notifications": notes}


async def staff_queue(conn) -> dict:
    refunds = await db.all_(conn, """SELECT r.id, r.order_id, r.amount_cents, r.reason, r.status, r.created_at, r.conversation_id,
               r.decided_by, r.stripe_status, r.stripe_refund_id, r.paid_at, c.name AS customer, o.status AS order_status,
               o.total_cents, o.delivered_at, o.payment_intent, a.summary,
               (SELECT count(*) FROM refunds p WHERE p.customer_id=r.customer_id AND p.status='paid') AS past_refunds
        FROM refunds r JOIN customers c ON c.id=r.customer_id JOIN orders o ON o.id=r.order_id JOIN actions a ON a.id=r.action_id
        ORDER BY (r.status='pending_approval') DESC, r.created_at DESC LIMIT 30""")
    returns = await db.all_(conn, """SELECT a.id, a.order_id, a.summary, a.conversation_id, a.created_at, c.name AS customer
        FROM actions a JOIN customers c ON c.id=a.customer_id WHERE a.kind='return' AND a.status='awaiting_parcel' ORDER BY a.created_at""")
    tickets = await db.all_(conn, """SELECT t.id, t.summary, t.status, t.conversation_id, t.created_at, c.name AS customer
        FROM tickets t JOIN customers c ON c.id=t.customer_id WHERE t.status IN ('open','taken')
        ORDER BY t.created_at DESC LIMIT 20""")
    return {"refunds": refunds, "returns": returns, "tickets": tickets}
