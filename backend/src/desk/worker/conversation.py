"""One chat as the worker sees it: the agent's memory of it, and what gets shown."""
from langchain_core.messages import AIMessage

from desk.core import security, tracing
from desk.storage import db, events


class Chats:
    def __init__(self, graph):
        self.graph = graph

    def config(self, who: security.Identity) -> dict:
        base = tracing.config_for(who.conversation, who.shop)
        return {**base, "recursion_limit": 30, "configurable": {
            "thread_id": f"{who.shop}:{who.conversation}", "shop": who.shop, "customer": who.customer, "conversation": who.conversation}}

    async def say(self, who: security.Identity, text: str) -> None:
        """A message the code wrote (exact amounts, no model): show it, and let the agent remember it."""
        await self.graph.aupdate_state(self.config(who), {"messages": [AIMessage(text)]}, as_node="reply")
        await events.emit(who.shop, who.conversation, "assistant_message", {"text": text, "sources": []})

    async def remember(self, who: security.Identity, message) -> None:
        """Keep what was said while a person had the chat, so the agent knows it afterwards."""
        await self.graph.aupdate_state(self.config(who), {"messages": [message]}, as_node="reply")

    async def person_has_chat(self, who: security.Identity) -> bool:
        async with db.shop(who.shop) as conn:
            return bool(await db.one(conn, "SELECT 1 FROM tickets WHERE conversation_id=%s AND status='taken'", (who.conversation,)))
