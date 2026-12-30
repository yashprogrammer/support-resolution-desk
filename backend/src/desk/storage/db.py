"""PostgreSQL. `shop(shop_id)` is the normal way in: row-level security then hides every other shop."""
import json
import pathlib
from contextlib import asynccontextmanager

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb, set_json_loads
from psycopg_pool import AsyncConnectionPool

from desk import config

set_json_loads(json.loads)
_pool: AsyncConnectionPool | None = None
SCHEMA = pathlib.Path(__file__).with_name("schema.sql")


async def pool() -> AsyncConnectionPool:
    global _pool
    if _pool is None:
        _pool = AsyncConnectionPool(config.DATABASE_URL, min_size=1, max_size=10, open=False,
                                    check=AsyncConnectionPool.check_connection, kwargs={"row_factory": dict_row})
        await _pool.open(wait=True, timeout=60)
    return _pool


async def close() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


@asynccontextmanager
async def shop(shop_id: str):
    """A transaction that can see and change one shop only."""
    async with (await pool()).connection() as conn, conn.transaction():
        await conn.execute("SET LOCAL ROLE desk_app")
        await conn.execute("SELECT set_config('app.shop', %s, true)", (shop_id,))
        yield conn


@asynccontextmanager
async def admin():
    """A transaction across shops: seeding, the outbox relay, and finding who a token belongs to."""
    async with (await pool()).connection() as conn, conn.transaction():
        yield conn


async def one(conn, sql: str, args=()):
    return await (await conn.execute(sql, args)).fetchone()


async def all_(conn, sql: str, args=()):
    return await (await conn.execute(sql, args)).fetchall()


__all__ = ["Jsonb", "admin", "all_", "close", "one", "pool", "shop"]
