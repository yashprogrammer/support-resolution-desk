"""The pretend shop: its orders, its refund rule and a tiny database.

The notebook and servers.py both use this file. The database is a small JSON file, so two programs see the same records.
"""
import json
import pathlib
import socket

ORDERS = {
    "NW-1001": {"item": "Two-person tent", "price": 249, "status": "not shipped yet"},
    "NW-1002": {"item": "Steel water bottle", "price": 18, "status": "on the way"},
}
LIMIT = 100     # dollars: up to this a refund is paid at once, above it a person decides

REFUNDS_INSTRUCTION = ("You are the refunds team. Always call the refund tool for the order. "
                       "Then report its status in one short sentence. Never say money was paid unless the status is 'paid'.")

# where servers.py listens
ORDERS_PORT, PAYMENTS_PORT, REFUNDS_PORT = 9101, 9102, 9103
ORDERS_URL = f"http://127.0.0.1:{ORDERS_PORT}/mcp"          # MCP server
PAYMENTS_URL = f"http://127.0.0.1:{PAYMENTS_PORT}/mcp"      # MCP server
REFUNDS_URL = f"http://127.0.0.1:{REFUNDS_PORT}"            # A2A agent

# --- the database ----------------------------------------------------------------------------------------------

DATA = pathlib.Path(__file__).with_name("shop_data.json")
SHOW = False    # servers.py sets this, so every action appears in its terminal


def _load() -> dict:
    return json.loads(DATA.read_text()) if DATA.exists() else {"refunds": {}, "approved": [], "log": []}


def _save(data: dict) -> None:
    DATA.write_text(json.dumps(data, indent=1))


def reset() -> None:
    """Forget all refunds, approvals and the log."""
    _save({"refunds": {}, "approved": [], "log": []})


def note(line: str) -> None:
    """Write down one action."""
    data = _load()
    data["log"].append(line)
    _save(data)
    if SHOW:
        print(line, flush=True)


def log() -> list:
    return _load()["log"]


def refund_of(order_id: str) -> dict | None:
    return _load()["refunds"].get(order_id)


def approve(order_id: str) -> None:
    """A person says yes. It is written in the shop's records, not just said in a chat."""
    data = _load()
    data["approved"].append(order_id)
    _save(data)
    note(f"Sam   approves {order_id}")


# --- the two tools ---------------------------------------------------------------------------------------------

def get_order(order_id: str) -> dict:
    """Look up one order: the item, its price in dollars and where it is."""
    note(f"tool  get_order({order_id})")
    return ORDERS.get(order_id, {"error": "no such order"})


def refund(order_id: str) -> dict:
    """Refund one order. The answer has a status: 'paid' or 'needs_approval'."""
    order = ORDERS.get(order_id)
    if not order:
        return {"error": "no such order"}
    data = _load()
    allowed = order["price"] <= LIMIT or order_id in data["approved"]       # the rule
    result = {"order_id": order_id, "amount": order["price"], "status": "paid" if allowed else "needs_approval"}
    data["refunds"][order_id] = result
    _save(data)
    note(f"tool  refund({order_id}) -> {result['status']}")
    return result                                                          # "paid" is a pretend payment


# --- are the servers running? ----------------------------------------------------------------------------------

def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def check_servers() -> None:
    for name, port in [("orders   (MCP)", ORDERS_PORT), ("payments (MCP)", PAYMENTS_PORT), ("refunds  (A2A)", REFUNDS_PORT)]:
        print(name, port, "running" if listening(port) else "NOT running: start servers.py first")
