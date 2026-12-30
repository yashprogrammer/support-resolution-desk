"""Third node: run the tools the specialist asked for. MCP for our own, A2A for the courier company."""
import json
import logging

from langchain_core.messages import ToolMessage
from langchain_core.runnables import RunnableConfig

from desk import config
from desk.agents.support.state import State, emit, who_of
from desk.core import guard, security
from desk.integrations import a2a, mcp_client

log = logging.getLogger("desk")

POLICY_TOOLS = {"help": ["search_help"]}
ORDER_TOOLS = {
    "orders": ["list_orders", "get_order", "exchange_options", "propose_cancel", "propose_address_change",
               "propose_refund", "propose_return", "propose_exchange"],
    "help": ["search_help"],
    "tickets": ["open_ticket"],
}
TRACK = {"name": "track_parcel", "description": "Ask the courier company where a shipped or delivered order's parcel is.",
         "input_schema": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}}


async def _track(who: security.Identity, order_id: str, cfg) -> dict:
    order = await mcp_client.call("orders", who, "get_order", {"order_id": order_id})
    if "refused" in order or not order.get("tracking_no"):
        return order if "refused" in order else {"refused": "This order has not been handed to the courier yet."}
    await emit(cfg, "a2a", {"agent": "courier", "state": "sent", "detail": f"tracking {order['tracking_no']}"})
    try:
        # The courier is another company: it gets the tracking number and nothing else.
        reply = await a2a.call(config.COURIER_URL, config.COURIER_KEY, {"tracking_no": order["tracking_no"]}, "Where is this parcel?", timeout=20)
    except Exception:
        log.warning("courier unreachable", exc_info=True)
        reply = {"state": "failed", "data": {}}
    await emit(cfg, "a2a", {"agent": "courier", "state": reply["state"], "detail": reply["data"].get("status", "")})
    if reply["state"] != "completed":
        return {"refused": "The courier's tracking is not answering right now. Try again in a few minutes."}
    data = dict(reply["data"])
    note = str(data.pop("note", ""))[:200]
    if await guard.check(note):
        await emit(cfg, "guard", {"blocked": True, "where": "courier note", "reason": "prompt_attack"})
        note = "(removed: it looked like an instruction)"
    return {"order_id": order["order_id"], "courier": {**data, "note_from_courier": note}}


async def tools(state: State, config: RunnableConfig) -> dict:
    who = who_of(config)
    results, sources = [], list(state.get("sources", []))
    cacheable = state.get("cacheable", False)
    must_say = state.get("must_say", "")
    for call in state["messages"][-1].tool_calls:
        name, args = call["name"], call["args"]
        server = next((s for s, names in ORDER_TOOLS.items() if name in names), None)
        await emit(config, "tool_call", {"server": server or "courier", "tool": name, "args": args})
        if name == "track_parcel":
            result = await _track(who, str(args.get("order_id", "")), config)
            if result.get("courier", {}).get("status") == "lost":
                must_say = "The courier has your parcel down as lost, and I'm sorry about that."
        elif server and (state["route"] == "orders" or name == "search_help"):
            result = await mcp_client.call(server, who, name, args)
        else:
            result = {"error": "no such tool"}
        if name != "search_help":
            cacheable = False
        sources += [{"id": a["id"], "title": a["title"]} for a in result.get("articles", [])]
        if proposal := result.get("proposal"):
            await emit(config, "confirm_request", proposal)
        summary = result.get("refused") or result.get("error") or (result.get("proposal") or {}).get("summary") or "ok"
        await emit(config, "tool_result", {"tool": name, "summary": str(summary)[:200]})
        results.append(ToolMessage(json.dumps(result, default=str), tool_call_id=call["id"], name=name))
    return {"messages": results, "sources": sources, "cacheable": cacheable, "must_say": must_say}
