"""Agent-to-agent (A2A): used only where a boundary is real, with another team or another company."""
import uuid

import httpx
import uvicorn
from a2a.client import ClientConfig, create_client
from a2a.helpers import get_data_parts, get_message_text, new_data_part, new_message, new_text_part
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill, Role, SendMessageRequest, TaskState
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from desk.core.security import RequireKey


def card(name: str, description: str, url: str, skill: str) -> AgentCard:
    return AgentCard(
        name=name, description=description, version="1.0.0", capabilities=AgentCapabilities(streaming=False),
        default_input_modes=["application/json"], default_output_modes=["application/json", "text/plain"],
        supported_interfaces=[AgentInterface(protocol_binding="JSONRPC", url=url.rstrip("/") + "/", protocol_version="1.0")],
        skills=[AgentSkill(id=skill, name=skill, description=description, tags=[skill])])


def serve(agent_card: AgentCard, executor, task_store, key: str, port: int) -> None:
    handler = DefaultRequestHandler(agent_executor=executor, task_store=task_store, agent_card=agent_card)
    health = Route("/health", lambda _r: PlainTextResponse("ok"))
    app = Starlette(routes=[health, *create_agent_card_routes(agent_card), *create_jsonrpc_routes(handler, "/")])
    uvicorn.run(RequireKey(app, key), host="0.0.0.0", port=port, log_level="warning")


async def call(url: str, key: str, data: dict, text: str, *, metadata: dict | None = None,
               task_id: str | None = None, context_id: str | None = None, timeout: float = 90) -> dict:
    """Send one message to another agent and return where its task stands."""
    async with httpx.AsyncClient(headers={"authorization": f"Bearer {key}"}, timeout=timeout) as http:
        client = await create_client(url, client_config=ClientConfig(streaming=False, httpx_client=http))
        message = new_message([new_text_part(text), new_data_part(data)], role=Role.ROLE_USER,
                              task_id=task_id, context_id=context_id or str(uuid.uuid4()))
        async for reply in client.send_message(SendMessageRequest(message=message, metadata=metadata or {})):
            task = reply.task
            parts = [p for artifact in task.artifacts for p in artifact.parts]
            if task.status.HasField("message"):
                parts += list(task.status.message.parts)
            datas = get_data_parts(parts)
            said = get_message_text(task.status.message) if task.status.HasField("message") else ""
            return {"state": TaskState.Name(task.status.state).removeprefix("TASK_STATE_").lower(),
                    "data": datas[-1] if datas else {}, "text": said, "task_id": task.id, "context_id": task.context_id}
    raise RuntimeError(f"no reply from {url}")
