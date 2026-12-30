import asyncio

from desk.knowledge import index
from desk.storage import db, redisq


async def main() -> None:
    print("indexed", await index.reindex(), "help articles")
    await redisq.cache_clear()          # old answers may quote the old text
    await db.close()


asyncio.run(main())
