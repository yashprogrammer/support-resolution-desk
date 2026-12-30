import asyncio
import logging

from desk.worker.runner import Worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
for noisy in ("httpx", "httpx2", "LiteLLM", "a2a", "mcp", "google_adk"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
asyncio.run(Worker().run())
