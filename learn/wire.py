"""The plumbing the lessons share, so each notebook can stay short.

You see A2A written out by hand in lesson 02, and MCP in lesson 04. This file is the same code, kept in one place.
"""
import json
import logging
import os
import socket
import threading
import time
import warnings

os.environ.setdefault("LITELLM_LOG", "ERROR")          # keep the libraries quiet in the notebooks
warnings.filterwarnings("ignore")
logging.getLogger().setLevel(logging.ERROR)

import httpx
import litellm
import uvicorn
from dotenv import find_dotenv, load_dotenv

litellm.suppress_debug_info = True                      # no help banners when a call is retried
load_dotenv(find_dotenv(usecwd=True))

MODEL = os.getenv("LEARN_MODEL", "us.anthropic.claude-haiku-4-5-20251001-v1:0")   # on Amazon Bedrock
REGION = os.getenv("AWS_REGION", "us-east-1")
ADK_MODEL = f"bedrock/converse/{MODEL}"

LOG: list[str] = []                                     # every MCP call and A2A task, in order


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(app, port: int) -> str:
    """Run a web app in the background of this notebook. Returns its address."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}"


# --- A2A -------------------------------------------------------------------------------------------------------

def serve_agent(name: str, description: str, executor) -> str:
    """Put an agent behind A2A. Returns its address."""
    from a2a.server.request_handlers import DefaultRequestHandler
    from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
    from a2a.server.tasks import InMemoryTaskStore
    from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill
    from starlette.applications import Starlette

    port = free_port()
    card = AgentCard(
        name=name, description=description, version="1.0.0", capabilities=AgentCapabilities(streaming=False),
        default_input_modes=["text/plain"], default_output_modes=["text/plain"],
        supported_interfaces=[AgentInterface(protocol_binding="JSONRPC", url=f"http://127.0.0.1:{port}/", protocol_version="1.0")],
        skills=[AgentSkill(id=name, name=name, description=description, tags=[name])])
    handler = DefaultRequestHandler(agent_executor=executor, task_store=InMemoryTaskStore(), agent_card=card)
    return start(Starlette(routes=[*create_agent_card_routes(card), *create_jsonrpc_routes(handler, "/")]), port)


async def ask_agent(url: str, text: str, task: dict | None = None) -> dict:
    """Send one message to another agent. Pass an earlier `task` to carry on with it."""
    from a2a.client import ClientConfig, create_client
    from a2a.helpers import get_data_parts, get_message_text, new_message, new_text_part
    from a2a.types import Role, SendMessageRequest, TaskState

    async with httpx.AsyncClient(timeout=90) as http:
        client = await create_client(url, client_config=ClientConfig(streaming=False, httpx_client=http))
        message = new_message([new_text_part(text)], role=Role.ROLE_USER,
                              task_id=task and task["task_id"], context_id=task and task["context_id"])
        async for reply in client.send_message(SendMessageRequest(message=message)):
            t = reply.task
            parts = [p for artifact in t.artifacts for p in artifact.parts]
            if t.status.HasField("message"):
                parts += list(t.status.message.parts)
            data = get_data_parts(parts)
            said = get_message_text(t.status.message) if t.status.HasField("message") else " ".join(p.text for p in parts)
            state = TaskState.Name(t.status.state).removeprefix("TASK_STATE_").lower()
            LOG.append(f"A2A  task {t.id[:8]} is {state}")
            return {"state": state, "text": said, "data": data[-1] if data else {}, "task_id": t.id, "context_id": t.context_id}


# --- MCP -------------------------------------------------------------------------------------------------------

async def mcp_tools(url: str) -> list:
    from mcp import Client
    async with Client(url) as client:
        return (await client.list_tools()).tools


async def mcp_call(url: str, tool: str, args: dict | None = None) -> dict:
    from mcp import Client
    async with Client(url) as client:
        reply = await client.call_tool(tool, args or {})
    text = "".join(getattr(c, "text", "") for c in reply.content)
    LOG.append(f"MCP  {tool}({', '.join(map(str, (args or {}).values()))})")
    return {"error": text[:300]} if reply.is_error else json.loads(text)
