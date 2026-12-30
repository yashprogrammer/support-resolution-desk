"""Serve MCP servers over HTTP.  `python -m desk.tools.app tools` or `... payments`"""
import contextlib
import sys

import uvicorn
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Mount, Route

from desk import config
from desk.core.security import RequireKey
from desk.storage import db


def build(which: str):
    if which == "payments":
        from desk.tools import payments
        servers, key, port = [payments.server], config.PAYMENTS_KEY, 8202
    else:
        from desk.tools import help, notify, orders, tickets
        servers, key, port = [orders.server, help.server, tickets.server, notify.server], config.TOOLS_KEY, 8201
    mounts = [Mount(f"/{s.name}", app=s.streamable_http_app(stateless_http=True, json_response=True, host="0.0.0.0")) for s in servers]

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        async with contextlib.AsyncExitStack() as stack:
            for s in servers:
                await stack.enter_async_context(s.session_manager.run())
            yield
        await db.close()

    health = Route("/health", lambda _r: PlainTextResponse("ok"))
    return RequireKey(Starlette(routes=[health, *mounts], lifespan=lifespan), key), port


if __name__ == "__main__":
    app, port = build(sys.argv[1] if len(sys.argv) > 1 else "tools")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")
