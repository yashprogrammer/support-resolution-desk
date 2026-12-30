"""Second node: the policy or orders specialist thinks, and may ask for tools."""
from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from desk import llm
from desk.agents.support.prompts import LIMIT_REPLY, ORDERS, POLICY
from desk.agents.support.state import State, recent, who_of
from desk.agents.support.toolbox import ORDER_TOOLS, POLICY_TOOLS, TRACK
from desk.integrations import mcp_client
from desk.storage import db, redisq


async def agent(state: State, config: RunnableConfig) -> dict:
    policy = state["route"] == "policy"
    async with db.shop(who_of(config).shop) as conn:
        shop = (await db.one(conn, "SELECT name FROM shops WHERE id=%s", (who_of(config).shop,)))["name"]
    schemas = []
    for server, names in (POLICY_TOOLS if policy else ORDER_TOOLS).items():
        schemas += await mcp_client.tool_schemas(server, names)
    if not policy:
        schemas.append(TRACK)
    if not await redisq.spend_model_call():
        return {"messages": [AIMessage(LIMIT_REPLY)], "cacheable": False}
    model = llm.chat("router" if policy else "agent").bind_tools(schemas)
    system = SystemMessage((POLICY if policy else ORDERS).format(shop=shop))
    reply = await model.ainvoke([system, *recent(state["messages"])], config)
    if state["steps"] >= 6 and reply.tool_calls:
        reply = AIMessage("I couldn't finish that. Could you tell me a bit more, or ask for a person?")
    return {"messages": [reply], "steps": state["steps"] + 1}
