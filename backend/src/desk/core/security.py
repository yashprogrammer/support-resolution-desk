"""Who is this request for? Services pass a short signed token; no model can write one."""
import hmac
import time
from dataclasses import dataclass

import jwt

from desk import config


@dataclass(frozen=True)
class Identity:
    shop: str
    customer: str
    conversation: str


def sign(who: Identity, seconds: int = 600) -> str:
    claims = {"shop": who.shop, "customer": who.customer, "conversation": who.conversation,
              "exp": int(time.time()) + seconds}
    return jwt.encode(claims, config.INTERNAL_SECRET, algorithm="HS256")


def read(token: str) -> Identity:
    claims = jwt.decode(token or "", config.INTERNAL_SECRET, algorithms=["HS256"], options={"require": ["exp"]})
    return Identity(claims["shop"], claims["customer"], claims["conversation"])


def same_key(header: str | None, key: str) -> bool:
    return hmac.compare_digest((header or "").encode(), f"Bearer {key}".encode())


class RequireKey:
    """ASGI middleware: a service key on every request, except health checks and agent cards."""

    def __init__(self, app, key: str):
        self.app, self.key = app, key

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope["path"]
            open_path = path == "/health" or path.startswith("/.well-known/")
            headers = dict(scope["headers"])
            if not open_path and not same_key(headers.get(b"authorization", b"").decode(), self.key):
                await send({"type": "http.response.start", "status": 401, "headers": []})
                await send({"type": "http.response.body", "body": b"no"})
                return
        await self.app(scope, receive, send)
