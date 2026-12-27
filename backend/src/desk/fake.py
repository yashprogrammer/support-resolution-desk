"""A stand-in model for tests: it follows keywords, so the whole system runs free and the same way every time."""
import re
import uuid

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult


def _call(name: str, args: dict) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"t{uuid.uuid4().hex[:12]}", "type": "tool_call"}])


def _answer(messages) -> AIMessage:
    system = messages[0].content if isinstance(messages[0], SystemMessage) else ""
    if system.startswith("Sort a customer"):
        last = messages[-1].content.split("Customer:")[-1].lower()
        if re.search(r"\b(human|person|agent)\b", last):
            return AIMessage("human")
        mine = re.search(r"\b(my|nw-|bb-|i |me )", last)
        rule = re.search(r"(policy|how long|what is|do you|can you return|returns|warranty|shipping cost|delivery cost)", last)
        return AIMessage("policy" if rule and not mine else "orders")
    last = messages[-1]
    if isinstance(last, ToolMessage):
        return AIMessage(f"Here is what I found: {last.content[:300]}")
    text = next(m.content for m in reversed(messages) if isinstance(m, HumanMessage))
    low = text.lower()
    order = (re.findall(r"\b(?:NW|BB)-\d{4}\b", text, re.I) or [""])[0].upper()
    if "return policy" in low or (not order and "my" not in low):
        return _call("search_help", {"query": text})
    if not order:
        return _call("list_orders", {})
    if "where" in low or "track" in low:
        return _call("track_parcel", {"order_id": order})
    if "cancel" in low:
        return _call("propose_cancel", {"order_id": order})
    if "address" in low:
        return _call("propose_address_change", {"order_id": order, "new_address": text.split(" to ")[-1]})
    if "exchange" in low:
        skus = re.findall(r"\b[A-Z]{2,}(?:-[A-Z0-9]+)+\b", text)
        skus = [s for s in skus if s != order]
        return _call("propose_exchange", {"order_id": order, "sku": skus[0], "new_sku": skus[1]})
    if "return" in low:
        return _call("propose_return", {"order_id": order, "reason": text})
    if re.search(r"refund|broken|damaged|lost", low):
        return _call("propose_refund", {"order_id": order, "reason": text})
    return _call("get_order", {"order_id": order})


class FakeChat(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=_answer(messages))])
