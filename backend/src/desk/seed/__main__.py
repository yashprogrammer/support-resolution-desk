import asyncio
import contextlib
import sys

from desk import config
from desk.seed import loader
from desk.storage import db, redisq


async def main() -> None:
    reset = "--reset" in sys.argv
    print("seeded" if await loader.seed(reset) else "already seeded", "-", config.MODEL_MODE, "embeddings")
    if reset:
        with contextlib.suppress(Exception):      # answers cached from the old data
            await redisq.cache_clear()
    await db.close()


asyncio.run(main())
