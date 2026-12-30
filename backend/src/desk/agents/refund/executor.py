"""The A2A side: receive a task, run the brain, report where the task stands."""
from a2a.helpers import get_data_parts, new_data_part, new_task_from_user_message, new_text_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.tasks import TaskUpdater

from desk import config
from desk.agents.refund.brain import run_adk, run_fixed
from desk.core import security


class Refunds(AgentExecutor):
    async def execute(self, context: RequestContext, queue) -> None:
        task = context.current_task or new_task_from_user_message(context.message)
        if not context.current_task:
            await queue.enqueue_event(task)
        updater = TaskUpdater(queue, task.id, task.context_id)
        data = (get_data_parts(context.message.parts) or [{}])[-1]
        steps: list = []
        try:
            who = security.read(context.metadata.get("token", ""))
            if config.MODEL_MODE == "fake":
                result = await run_fixed(who, data, steps)
            else:
                request = (f"New request. Action id: {data['action_id']}" if data.get("action") == "open"
                           else f"Resumed request. Refund id: {data['refund_id']}")
                result = await run_adk(who, request, steps)
                if result.get("status") == "approved":      # the model stopped early: finish with the fixed steps
                    result = await run_fixed(who, {"action": "resume", "refund_id": result["refund_id"]}, steps)
        except Exception as error:
            await updater.failed(updater.new_agent_message([new_text_part(f"Refund agent error: {type(error).__name__}")]))
            raise
        answer = [new_data_part({**result, "steps": steps})]
        status = result.get("status")
        if status == "pending_approval":
            await updater.requires_input(updater.new_agent_message([new_text_part("Waiting for a person to approve."), *answer]))
        elif status in ("paid", "rejected") or "refused" in result:
            await updater.add_artifact(answer)
            await updater.complete()
        else:
            await updater.failed(updater.new_agent_message([new_text_part("The refund was not finished."), *answer]))

    async def cancel(self, context: RequestContext, queue) -> None:
        raise NotImplementedError
