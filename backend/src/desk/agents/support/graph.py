"""The shape of the graph. Each node lives in its own module."""
from langgraph.graph import END, START, StateGraph

from desk.agents.support.answer import reply
from desk.agents.support.routing import route
from desk.agents.support.specialist import agent
from desk.agents.support.state import State
from desk.agents.support.toolbox import tools


def build(checkpointer):
    g = StateGraph(State)
    g.add_node("route", route)
    g.add_node("agent", agent)
    g.add_node("tools", tools)
    g.add_node("reply", reply)
    g.add_edge(START, "route")
    g.add_conditional_edges("route", lambda s: "reply" if s["route"] == "done" else "agent", ["reply", "agent"])
    g.add_conditional_edges("agent", lambda s: "tools" if s["messages"][-1].tool_calls else "reply", ["tools", "reply"])
    g.add_edge("tools", "agent")
    g.add_edge("reply", END)
    return g.compile(checkpointer=checkpointer)
