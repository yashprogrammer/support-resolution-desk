"""First node: decide who handles the message, or answer from the cache."""
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from desk import llm
from desk.agents.support.prompts import LIMIT_REPLY, ROUTER
from desk.agents.support.state import State, emit, question_of, who_of
from desk.integrations import mcp_client
from desk.storage import redisq


async def route(state: State, config: RunnableConfig) -> dict:
    who = who_of(config)
    fresh = {"steps": 0, "sources": [], "cacheable": False, "must_say": ""}
    if not await redisq.spend_model_call():
        return {**fresh, "route": "done", "messages": [AIMessage(LIMIT_REPLY)]}
    said = [f"{'Customer' if isinstance(m, HumanMessage) else 'Assistant'}: {llm.text_of(m)[:300]}"
            for m in state["messages"][-8:] if isinstance(m, (HumanMessage, AIMessage)) and llm.text_of(m)]
    reply = await llm.chat("router").ainvoke([SystemMessage(ROUTER), HumanMessage("\n".join(said))], config)
    word = llm.text_of(reply).strip().lower()
    to = next((w for w in ("policy", "human", "orders") if w in word), "orders")
    await emit(config, "route", {"to": to})
    first = sum(isinstance(m, HumanMessage) for m in state["messages"]) == 1
    if to == "policy" and first:
        vector = (await llm.embed([question_of(state)]))[0]
        hit = await redisq.cache_get(who.shop, vector)
        await emit(config, "cache", {"hit": bool(hit)})
        if hit:
            return {**fresh, "route": "done", "sources": hit["sources"], "messages": [AIMessage(hit["text"])]}
        fresh["cacheable"] = True
    if to == "human":
        ticket = await mcp_client.call("tickets", who, "open_ticket", {"summary": question_of(state)[:300]})
        await emit(config, "tool_call", {"server": "tickets", "tool": "open_ticket", "args": {}})
        text = f"I've asked a person on our team to take over. Your ticket is {ticket.get('ticket_id', 'open')}."
        return {**fresh, "route": "done", "messages": [AIMessage(text)]}
    return {**fresh, "route": to}
