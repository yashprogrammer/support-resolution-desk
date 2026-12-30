"""Puts the routes together and prepares the stores on start."""
import contextlib

from fastapi import FastAPI

from desk.api.routes import chat, orders, session, staff, tickets
from desk.seed import loader
from desk.storage import db, redisq


@contextlib.asynccontextmanager
async def lifespan(_app):
    await loader.seed()
    await redisq.ensure_group()
    with contextlib.suppress(Exception):
        await redisq.ensure_index()
    yield
    await db.close()


app = FastAPI(title="Support resolution desk", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
for module in (session, orders, chat, staff, tickets):
    app.include_router(module.router)
