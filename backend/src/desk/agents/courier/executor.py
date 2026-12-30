"""The A2A side of the courier."""
import asyncio
import os

from a2a.helpers import get_data_parts, new_data_part, new_task_from_user_message, new_text_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.tasks import TaskUpdater

from desk import config
from desk.agents.courier.model import ask_model
from desk.agents.courier.parcels import lookup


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
            text = await asyncio.to_thread(ask_model, tracking)
        await updater.add_artifact([new_data_part(parcel), new_text_part(text)])
        await updater.complete(updater.new_agent_message([new_text_part(text)]))

    async def cancel(self, context: RequestContext, queue) -> None:
        raise NotImplementedError
