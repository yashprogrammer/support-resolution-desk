"""Create the tables and fill them with the demo's shops, orders and help articles."""
from datetime import UTC, datetime, timedelta

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from desk import config
from desk.knowledge import index
from desk.seed import catalog
from desk.storage import db


async def migrate() -> None:
    async with db.admin() as conn:
        await conn.execute("SELECT pg_advisory_xact_lock(4242)")
        await conn.execute(db.SCHEMA.read_text())
    async with AsyncPostgresSaver.from_conn_string(config.DATABASE_URL) as saver:   # the agent's checkpoint tables
        await saver.setup()


async def seed(reset: bool = False) -> bool:
    await migrate()
    async with db.admin() as conn:
        await conn.execute("SELECT pg_advisory_xact_lock(4242)")
        if reset:
            await conn.execute("TRUNCATE shops, customers, products, orders, order_items, conversations, events, "
                               "actions, refunds, tickets, notifications, articles, jobs CASCADE")
            for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
                if (await db.one(conn, "SELECT to_regclass(%s) AS t", (table,)))["t"]:
                    await conn.execute(f"TRUNCATE {table}")
        elif await db.one(conn, "SELECT 1 FROM shops"):
            return False
        now = datetime.now(UTC)
        addresses = {}
        for shop_id, name, limit, window in catalog.SHOPS:
            await conn.execute("INSERT INTO shops VALUES (%s,%s,%s,%s)", (shop_id, name, limit, window))
        for cid, shop_id, name, email, address in catalog.CUSTOMERS:
            addresses[cid] = (shop_id, address)
            await conn.execute("INSERT INTO customers VALUES (%s,%s,%s,%s)", (cid, shop_id, name, email))
        products = {}
        for shop_id, sku, family, name, price, stock in catalog.PRODUCTS:
            products[sku] = (name, price)
            await conn.execute("INSERT INTO products VALUES (%s,%s,%s,%s,%s,%s)", (shop_id, sku, family, name, price, stock))
        for oid, cid, status, items, placed, delivered, tracking in catalog.ORDERS:
            shop_id, address = addresses[cid]
            total = sum(products[sku][1] * qty for sku, qty in items)
            await conn.execute(
                "INSERT INTO orders (id, shop_id, customer_id, status, total_cents, address, placed_at, delivered_at, tracking_no) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (oid, shop_id, cid, status, total, address, now - timedelta(days=placed),
                 None if delivered is None else now - timedelta(days=delivered), tracking))
            for sku, qty in items:
                await conn.execute("INSERT INTO order_items (shop_id, order_id, sku, name, qty, price_cents) VALUES (%s,%s,%s,%s,%s,%s)",
                                   (shop_id, oid, sku, products[sku][0], qty, products[sku][1]))
        await index.store(conn)
    return True
