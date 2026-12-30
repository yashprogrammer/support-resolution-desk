"""Last node: check the answer, cache it if it came from help articles, and send it."""
import asyncio

from langchain_core.runnables import RunnableConfig

from desk import llm
from desk.agents.support.state import State, emit, question_of, who_of
from desk.core import guard
from desk.storage import redisq


async def reply(state: State, config: RunnableConfig) -> dict:
    who = who_of(config)
    text = llm.text_of(state["messages"][-1]).strip() or "Sorry, I didn't catch that."
    if state.get("must_say") and "lost" not in text.lower():
        text = f"{state['must_say']} {text}"
    if await guard.check(text, "OUTPUT"):
        await emit(config, "guard", {"blocked": True, "where": "answer"})
        text = "I can't share that. I've kept your details safe; please ask in another way."
    sources = list({s["id"]: s for s in state.get("sources", [])}.values())
    if state.get("cacheable") and sources:
        vector = (await asyncio.wait_for(llm.embed([question_of(state)]), 20))[0]
        await redisq.cache_put(who.shop, vector, {"text": text, "sources": sources})
    await emit(config, "assistant_message", {"text": text, "sources": sources})
    return {}
