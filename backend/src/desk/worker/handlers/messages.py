"""A message from the customer, or from the person who took over."""
from langchain_core.messages import AIMessage, HumanMessage

from desk.core import guard
from desk.storage import events
from desk.worker.conversation import Chats


async def on_message(chats: Chats, who, job) -> None:
    cfg = chats.config(who)
    text, message_id = job["payload"]["text"], job["id"]
    state = await chats.graph.aget_state(cfg)
    seen = any(m.id == message_id for m in state.values.get("messages", []))
    if seen:                                            # a dead worker started this: carry on from its checkpoint
        if state.next:
            await chats.graph.ainvoke(None, cfg)
        return
    if await chats.person_has_chat(who):                # a person reads and answers; the agent stays quiet
        if not await guard.check(text):
            await chats.remember(who, HumanMessage(guard.redact(text), id=message_id))
        return
    if reason := await guard.check(text):
        await events.emit(who.shop, who.conversation, "guard", {"blocked": True, "where": "message", "reason": reason})
        await events.emit(who.shop, who.conversation, "assistant_message",
                          {"text": "I can't help with that. I can answer questions about your orders and this shop's rules.", "sources": []})
        return
    await chats.graph.ainvoke({"messages": [HumanMessage(guard.redact(text), id=message_id)]}, cfg)


async def on_staff_reply(chats: Chats, who, job) -> None:
    said = job["payload"]
    await chats.remember(who, AIMessage(f"[{said['by']} from the support team wrote] {said['text']}", id=job["id"]))
