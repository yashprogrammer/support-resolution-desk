"""The courier company's own agent. It knows parcels and nothing about our shops or customers.
`python -m desk.agents.courier`   COURIER_MODE=normal|slow|down"""
import asyncio
import os

from a2a.helpers import get_data_parts, new_data_part, new_task_from_user_message, new_text_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater

from desk import a2a, config
from desk.catalog import PARCELS

PROMPT = ("You are the tracking assistant of a parcel courier. Call lookup_parcel, then answer in one or two plain "
          "sentences with the status, last location and expected arrival. Never discuss anything but parcels.")
TOOL = {"toolSpec": {"name": "lookup_parcel", "description": "Look up a parcel by tracking number.",
                     "inputSchema": {"json": {"type": "object", "properties": {"tracking_no": {"type": "string"}}, "required": ["tracking_no"]}}}}


def lookup(tracking_no: str) -> dict:
    parcel = PARCELS.get(tracking_no)
    return {"tracking_no": tracking_no, **parcel} if parcel else {"tracking_no": tracking_no, "status": "unknown"}


def _ask_model(tracking_no: str) -> str:
    from desk.llm import _bedrock
    messages = [{"role": "user", "content": [{"text": f"Where is parcel {tracking_no}?"}]}]
    for _ in range(3):
        reply = _bedrock().converse(modelId=config.COURIER_MODEL, system=[{"text": PROMPT}], messages=messages,
                                    toolConfig={"tools": [TOOL]}, inferenceConfig={"maxTokens": 300, "temperature": 0})
        message = reply["output"]["message"]
        messages.append(message)
        uses = [b["toolUse"] for b in message["content"] if "toolUse" in b]
        if not uses:
            return " ".join(b.get("text", "") for b in message["content"]).strip()
        messages.append({"role": "user", "content": [
            {"toolResult": {"toolUseId": u["toolUseId"], "content": [{"json": lookup(u["input"].get("tracking_no", ""))}]}} for u in uses]})
    return ""


class Courier(AgentExecutor):
    async def execute(self, context: RequestContext, queue) -> None:
        task = context.current_task or new_task_from_user_message(context.message)
        if not context.current_task:
            await queue.enqueue_event(task)
        updater = TaskUpdater(queue, task.id, task.context_id)
        mode = os.getenv("COURIER_MODE", "normal")
        if mode == "slow":
            await asyncio.sleep(8)
        data = (get_data_parts(context.message.parts) or [{}])[-1]
        tracking = str(data.get("tracking_no", ""))[:20]
        if mode == "down":
            await updater.failed(updater.new_agent_message([new_text_part("Tracking is unavailable.")]))
            return
        parcel = lookup(tracking)
        if config.MODEL_MODE == "fake":
            text = f"Parcel {tracking}: {parcel['status']}, {parcel.get('location', 'no location')}. {parcel.get('note', '')}"
        else:
            text = await asyncio.to_thread(_ask_model, tracking)
        await updater.add_artifact([new_data_part(parcel), new_text_part(text)])
        await updater.complete(updater.new_agent_message([new_text_part(text)]))

    async def cancel(self, context: RequestContext, queue) -> None:
        raise NotImplementedError


if __name__ == "__main__":
    url = os.getenv("COURIER_PUBLIC_URL", config.COURIER_URL)
    a2a.serve(a2a.card("courier-tracking", "Where is a parcel?", url, "track_parcel"), Courier(), InMemoryTaskStore(), config.COURIER_KEY, 8204)
