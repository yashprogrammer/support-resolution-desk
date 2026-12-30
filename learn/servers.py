"""The three servers the notebook talks to. Run this in its own terminal and leave it running.

    python servers.py          stop it with Ctrl+C

    port 9101   orders      MCP server
    port 9102   payments    MCP server
    port 9103   refunds     a Google ADK agent, reachable over A2A
"""
import asyncio
import logging
import os
import re
import sys
import warnings
from uuid import uuid4

warnings.filterwarnings("ignore")
logging.basicConfig(level=logging.ERROR)          # show real problems only

import uvicorn
from a2a.helpers import new_data_part, new_message, new_task_from_user_message, new_text_part
from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill, Role
from dotenv import find_dotenv, load_dotenv
from google.adk.agents import LlmAgent
from google.adk.integrations.openai import OpenAILlm
from google.adk.runners import InMemoryRunner
from google.adk.tools.mcp_tool import McpToolset, StreamableHTTPConnectionParams
from mcp.server.fastmcp import FastMCP
from starlette.applications import Starlette

import shop

load_dotenv(find_dotenv(usecwd=True))
MODEL = "openai/gpt-oss-120b"
shop.SHOW = True


# --- 1. the two MCP tool servers -------------------------------------------------------------------------------

def tool_server(name, function):
    server = FastMCP(name, stateless_http=True, json_response=True, log_level="ERROR")
    server.add_tool(function)                     # the tool describes itself: name, docstring and inputs
    return server.streamable_http_app()


# --- 2. the refunds agent (Google ADK), which pays through the payments server ---------------------------------

def make_refunds_agent():
    groq = OpenAILlm(model=MODEL, api_key=os.environ["GROQ_API_KEY"], base_url="https://api.groq.com/openai/v1")
    payments = McpToolset(connection_params=StreamableHTTPConnectionParams(url=shop.PAYMENTS_URL))
    return LlmAgent(name="refunds", model=groq, instruction=shop.REFUNDS_INSTRUCTION, tools=[payments])


async def run_agent(agent, text):
    runner = InMemoryRunner(agent=agent, app_name="shop")
    events = await runner.run_debug(text, session_id=uuid4().hex, quiet=True)
    return [p.text for e in events if e.content for p in e.content.parts if p.text and not p.thought][-1]


# --- 3. A2A: what to do with a task, and the card that says who we are -----------------------------------------

class RefundsDesk(AgentExecutor):
    def __init__(self):
        self.agent = make_refunds_agent()

    async def execute(self, context, queue):
        found = re.search(r"NW-\d+", context.get_user_input())

        if not found and not context.current_task:          # a quick question: reply with a Message, no task
            hello = "I refund orders. Send me an order number, like NW-1001."
            await queue.enqueue_event(new_message([new_text_part(hello)], context_id=context.context_id, role=Role.ROLE_AGENT))
            return

        task = context.current_task or new_task_from_user_message(context.message)
        if not context.current_task:
            await queue.enqueue_event(task)                 # real work: "I have your task"
        work = TaskUpdater(queue, task.id, task.context_id)
        if not found:
            await work.requires_input(work.new_agent_message([new_text_part("Which order number?")]))
            return

        order_id = found.group()
        sentence = await run_agent(self.agent, f"Refund order {order_id}.")
        record = shop.refund_of(order_id) or {"order_id": order_id, "status": "not found"}
        parts = [new_text_part(sentence), new_data_part(record)]     # words for people, data for programs

        if record["status"] == "needs_approval":
            await work.requires_input(work.new_agent_message(parts))  # paused: not failed, not done
            shop.note(f"A2A   task {task.id[:8]} is input_required")
        else:
            await work.add_artifact(parts, name="refund-receipt")     # the result
            await work.complete()
            shop.note(f"A2A   task {task.id[:8]} is completed")

    async def cancel(self, context, queue):
        raise NotImplementedError


def refunds_app():
    card = AgentCard(
        name="refunds-team", description="Refunds an order under the shop's rules.", version="1.0.0",
        capabilities=AgentCapabilities(streaming=False),
        default_input_modes=["text/plain"], default_output_modes=["text/plain"],
        supported_interfaces=[AgentInterface(protocol_binding="JSONRPC", url=shop.REFUNDS_URL + "/", protocol_version="1.0")],
        skills=[AgentSkill(id="refund", name="refund", description="Refund an order", tags=["refund"],
                           examples=["Please refund order NW-1002."])])
    handler = DefaultRequestHandler(agent_executor=RefundsDesk(), task_store=InMemoryTaskStore(), agent_card=card)
    return Starlette(routes=[*create_agent_card_routes(card), *create_jsonrpc_routes(handler, "/")])


# --- start all three -------------------------------------------------------------------------------------------

async def main():
    if not os.getenv("GROQ_API_KEY"):
        sys.exit("No GROQ_API_KEY. Put GROQ_API_KEY=... in a .env file, then run this again.")
    ports = [shop.ORDERS_PORT, shop.PAYMENTS_PORT, shop.REFUNDS_PORT]
    busy = [port for port in ports if shop.listening(port)]
    if busy:
        sys.exit(f"Port {busy[0]} is already in use. Is servers.py running in another terminal?")

    apps = [tool_server("orders", shop.get_order), tool_server("payments", shop.refund), refunds_app()]
    servers = [uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
               for app, port in zip(apps, ports)]
    print("orders   (MCP)", shop.ORDERS_URL)
    print("payments (MCP)", shop.PAYMENTS_URL)
    print("refunds  (A2A)", shop.REFUNDS_URL)
    print("\nRunning. Leave this terminal open and go back to the notebook. Stop with Ctrl+C.\n", flush=True)
    await asyncio.gather(*(server.serve() for server in servers))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nServers stopped.")
