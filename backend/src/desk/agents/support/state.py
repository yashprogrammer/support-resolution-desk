"""What the graph remembers while it works on one chat."""
from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph.message import add_messages

from desk import llm
from desk.core import security
from desk.storage import events


class State(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    route: str
    steps: int
    sources: list
    cacheable: bool
    must_say: str  # a fact the answer may not leave out, whatever the model writes


def who_of(cfg: RunnableConfig) -> security.Identity:
    c = cfg["configurable"]
    return security.Identity(c["shop"], c["customer"], c["conversation"])


async def emit(cfg, type_: str, data: dict):
    who = who_of(cfg)
    await events.emit(who.shop, who.conversation, type_, data)


def recent(messages: list, turns: int = 8) -> list:
    """The last few turns, cut only where a customer message starts, so tool calls stay with their results."""
    starts = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
    return messages[starts[-turns]:] if len(starts) > turns else messages


def question_of(state: State) -> str:
    return next(llm.text_of(m) for m in reversed(state["messages"]) if isinstance(m, HumanMessage))
