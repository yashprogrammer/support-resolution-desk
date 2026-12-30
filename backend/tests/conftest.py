"""The whole system, for real: six processes, PostgreSQL and Valkey. Only the model and the bank are stand-ins."""
import os
import pathlib
import subprocess
import sys
import time
import uuid

import httpx
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:9100"
ENV = {
    "MODEL_MODE": "fake", "PAYMENTS_MODE": "fake", "AUTH_MODE": "local", "APP_ENV": "local",
    "DATABASE_URL": "postgresql://desk:desk@localhost:5440/desk_test", "REDIS_URL": "redis://localhost:6390/0", "PORT": "9100",
    "TOOLS_URL": "http://127.0.0.1:9101", "PAYMENTS_URL": "http://127.0.0.1:9102",
    "REFUND_AGENT_URL": "http://127.0.0.1:9103", "COURIER_URL": "http://127.0.0.1:9104", "RATE_PER_MINUTE": "1000", "QUEUE_STREAM": "desk:test:jobs",
    "LANGFUSE_PUBLIC_KEY": "", "LANGFUSE_SECRET_KEY": "", "GUARDRAIL_ID": "",
    "MAIL_MODE": "fake", "MAIL_TO": "inbox@example.com", "RESEND_API_KEY": "", "KNOWLEDGE_BUCKET": "",
}
# the services listen on fixed ports by default; tests use their own, so a running dev stack is not disturbed
SERVE = """
import sys, uvicorn, runpy
real, port = uvicorn.run, int(sys.argv[1])
uvicorn.run = lambda app, **kw: real(app, **{**kw, "port": port})
sys.argv = [sys.argv[2], *sys.argv[3:]]
runpy.run_module(sys.argv[0], run_name="__main__")
"""
os.environ.update(ENV)


def start(port, *module):
    return subprocess.Popen([sys.executable, "-c", SERVE, str(port), *module], env={**os.environ, **ENV})


def wait_for(url, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.3)
    raise RuntimeError(f"{url} did not start")


def psql(sql, database="desk"):
    return subprocess.run(["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "desk", "-d", database, "-tAc", sql],
                          cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture(scope="session")
def system():
    subprocess.run(["docker", "compose", "up", "-d", "--wait"], cwd=ROOT, check=True)
    psql("DROP DATABASE IF EXISTS desk_test WITH (FORCE)")
    psql("CREATE DATABASE desk_test")
    subprocess.run(["docker", "compose", "exec", "-T", "valkey", "valkey-cli", "FLUSHALL"], cwd=ROOT, check=True, capture_output=True)
    subprocess.run([sys.executable, "-m", "desk.seed"], env={**os.environ, **ENV}, check=True)
    running = [start(9101, "desk.tools.app", "tools"), start(9102, "desk.tools.app", "payments"),
               start(9104, "desk.agents.courier"), start(9103, "desk.agents.refund"), start(9100, "desk.api")]
    for port in (9101, 9102, 9103, 9104, 9100):
        wait_for(f"http://127.0.0.1:{port}/health")
    workers = [subprocess.Popen([sys.executable, "-m", "desk.worker"], env={**os.environ, **ENV}) for _ in range(2)]
    yield {"workers": workers}
    for p in running + workers:
        p.terminate()
    for p in running + workers:
        p.wait(timeout=15)


class Person:
    def __init__(self, persona):
        reply = httpx.post(f"{BASE}/api/demo-login", json={"persona": persona}).json()
        self.http = httpx.Client(base_url=BASE, headers={"authorization": f"Bearer {reply['token']}"}, timeout=30)
        self.chat = None

    def new_chat(self):
        self.chat = self.http.post("/api/conversations").json()["id"]
        return self

    def events(self):
        return self.http.get(f"/api/conversations/{self.chat}/history").json()["events"]

    def wait(self, test, seconds=40, after=0):
        end = time.time() + seconds
        while time.time() < end:
            for event in self.events():
                if event["id"] > after and test(event):
                    return event
            time.sleep(0.2)
        raise AssertionError(f"never happened. Events: {[(e['type'], e['data']) for e in self.events()][-12:]}")

    def say(self, text):
        """Send a message and return the assistant's answer."""
        if not self.chat:
            self.new_chat()
        last = max([e["id"] for e in self.events()], default=0)
        self.http.post(f"/api/conversations/{self.chat}/messages", json={"text": text, "client_id": uuid.uuid4().hex}).raise_for_status()
        answer = self.wait(lambda e: e["type"] == "assistant_message", after=last)
        self.wait(lambda e: e["type"] == "done", after=last)
        self.turn = [e for e in self.events() if e["id"] > last]
        return answer["data"]["text"]

    def proposal(self):
        return next(e["data"] for e in reversed(self.events()) if e["type"] == "confirm_request")

    def confirm(self):
        last = max(e["id"] for e in self.events())
        action = self.proposal()["id"]
        self.http.post(f"/api/actions/{action}/confirm").raise_for_status()
        self.wait(lambda e: e["type"] == "done", after=last)
        self.turn = [e for e in self.events() if e["id"] > last]
        return [e["data"]["text"] for e in self.turn if e["type"] == "assistant_message"]


@pytest.fixture
def maya(system):
    return Person("maya")


@pytest.fixture
def leo(system):
    return Person("leo")


@pytest.fixture
def sam(system):
    return Person("sam")


@pytest.fixture
def priya(system):
    return Person("priya")
