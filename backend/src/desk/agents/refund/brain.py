"""How the refunds agent works a case: with a model (ADK), or with the same fixed steps for tests."""
import uuid

from desk import config
from desk.core import security
from desk.integrations import mcp_client

INSTRUCTION = """You are the refunds team's agent. Use the tools, never guess.
For a new request: call open_refund with the action id. If the refund status is "approved", call pay_refund.
If it is "pending_approval", do not pay: a person has to approve it first.
For a resumed request: call get_refund. Pay it only if the status is "approved".
Finish with one short sentence saying what happened."""


async def run_adk(who: security.Identity, request: str, steps: list) -> dict:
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


async def run_fixed(who: security.Identity, data: dict, steps: list) -> dict:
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
