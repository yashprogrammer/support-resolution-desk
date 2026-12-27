"""The refunds team's agent, built with Google ADK. It alone holds the key to the payments server.
`python -m desk.agents.refund`"""
import os
import uuid

from a2a.helpers import get_data_parts, new_data_part, new_task_from_user_message, new_text_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.tasks import DatabaseTaskStore, TaskUpdater
from sqlalchemy.ext.asyncio import create_async_engine

from desk import a2a, config, mcp_client, security

INSTRUCTION = """You are the refunds team's agent. Use the tools, never guess.
For a new request: call open_refund with the action id. If the refund status is "approved", call pay_refund.
If it is "pending_approval", do not pay: a person has to approve it first.
For a resumed request: call get_refund. Pay it only if the status is "approved".
Finish with one short sentence saying what happened."""


async def _run_adk(who: security.Identity, request: str, steps: list) -> dict:
    """Let the ADK agent work. Returns the last refund record any tool gave back."""
    from google.adk.agents import LlmAgent
    from google.adk.models.lite_llm import LiteLlm
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    seen: dict = {}

    async def use(tool: str, args: dict) -> dict:
        result = await mcp_client.call("payments", who, tool, args)
        steps.append({"tool": tool, "result": result.get("status") or result.get("refused") or result.get("error", "")})
        seen.update(result)
        return result

    async def open_refund(action_id: str) -> dict:
        """Create the refund for a confirmed request."""
        return await use("open_refund", {"action_id": action_id})

    async def pay_refund(refund_id: str) -> dict:
        """Pay an approved refund."""
        return await use("pay_refund", {"refund_id": refund_id})

    async def get_refund(refund_id: str) -> dict:
        """Look up a refund."""
        return await use("get_refund", {"refund_id": refund_id})

    agent = LlmAgent(name="refunds", model=LiteLlm(model=config.ADK_MODEL, temperature=0), instruction=INSTRUCTION,
                     tools=[open_refund, pay_refund, get_refund])
    sessions = InMemorySessionService()
    session = str(uuid.uuid4())
    await sessions.create_session(app_name="refunds", user_id=who.customer, session_id=session)
    runner = Runner(agent=agent, app_name="refunds", session_service=sessions)
    async for _ in runner.run_async(user_id=who.customer, session_id=session,
                                    new_message=types.Content(role="user", parts=[types.Part(text=request)])):
        pass
    return seen


async def _run_fixed(who: security.Identity, data: dict, steps: list) -> dict:
    """The same steps without a model, for tests."""
    if data["action"] == "open":
        result = await mcp_client.call("payments", who, "open_refund", {"action_id": data["action_id"]})
    else:
        result = await mcp_client.call("payments", who, "get_refund", {"refund_id": data["refund_id"]})
    steps.append({"tool": f"{data['action']}_refund", "result": result.get("status") or result.get("refused", "")})
    if result.get("status") == "approved":
        result = await mcp_client.call("payments", who, "pay_refund", {"refund_id": result["refund_id"]})
        steps.append({"tool": "pay_refund", "result": result.get("status") or result.get("refused", "")})
    return result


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
                result = await _run_fixed(who, data, steps)
            else:
                request = (f"New request. Action id: {data['action_id']}" if data.get("action") == "open"
                           else f"Resumed request. Refund id: {data['refund_id']}")
                result = await _run_adk(who, request, steps)
                if result.get("status") == "approved":      # the model stopped early: finish with the fixed steps
                    result = await _run_fixed(who, {"action": "resume", "refund_id": result["refund_id"]}, steps)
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


if __name__ == "__main__":
    url = os.getenv("REFUND_PUBLIC_URL", config.REFUND_AGENT_URL)
    engine = create_async_engine(config.DATABASE_URL.replace("postgresql://", "postgresql+psycopg://"), pool_pre_ping=True)
    a2a.serve(a2a.card("refunds-team", "Opens and pays refunds under the shop's rules.", url, "refund"),
              Refunds(), DatabaseTaskStore(engine), config.REFUND_AGENT_KEY, 8203)
