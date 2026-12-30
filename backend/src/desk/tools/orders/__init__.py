"""The orders MCP server: look, propose a change, carry out a confirmed one."""
from desk.tools.orders import execute, lookup, proposals  # noqa: F401  importing registers the tools, in this order
from desk.tools.orders.server import server

__all__ = ["server"]
