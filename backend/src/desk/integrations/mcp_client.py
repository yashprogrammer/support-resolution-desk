"""Call a tool on one of our MCP servers, on behalf of one signed-in customer."""
import json

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from desk import config
from desk.core import security


def _where(server: str) -> tuple[str, str]:
    if server == "payments":
        return f"{config.PAYMENTS_URL}/payments/mcp", config.PAYMENTS_KEY
    return f"{config.TOOLS_URL}/{server}/mcp", config.TOOLS_KEY


def _headers(server: str, who: security.Identity | None) -> dict:
    headers = {"authorization": f"Bearer {_where(server)[1]}"}
    if who:
        headers["x-desk-context"] = security.sign(who)
    return headers


async def call(server: str, who: security.Identity, tool: str, args: dict | None = None) -> dict:
    url = _where(server)[0]
    async with httpx2.AsyncClient(headers=_headers(server, who), timeout=40) as http:
        async with Client(streamable_http_client(url, http_client=http)) as client:
            reply = await client.call_tool(tool, args or {})
    text = "".join(getattr(c, "text", "") for c in reply.content)
    if reply.is_error:
        return {"error": text[:300]}
    return json.loads(text)


_schemas: dict[str, list] = {}


async def tool_schemas(server: str, names: list[str]) -> list[dict]:
    """Ask the MCP server what its tools look like, and keep only the ones a model may use."""
    if server not in _schemas:
        url = _where(server)[0]
        async with httpx2.AsyncClient(headers=_headers(server, None), timeout=40) as http:
            async with Client(streamable_http_client(url, http_client=http)) as client:
                _schemas[server] = (await client.list_tools()).tools
    return [{"name": t.name, "description": t.description, "input_schema": t.input_schema}
            for t in _schemas[server] if t.name in names]


__all__ = ["call", "tool_schemas"]
