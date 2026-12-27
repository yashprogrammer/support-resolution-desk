"""Release gate: play real situations against a running desk with real models, then score them.

    uv run --project backend python scripts/dev.py                 (in one terminal, on fresh data)
    uv run --no-project --with deepeval --with aiobotocore --with httpx deepeval test run evals/test_desk.py

Code checks come first (which tools ran, whether a confirmation was asked, nothing paid);
then a model judges the wording of the reply. Nothing is confirmed, so no data changes.
"""
import json
import os
import pathlib
import time
import uuid

import httpx
import pytest
from deepeval import assert_test
from deepeval.metrics import GEval
from deepeval.models import AmazonBedrockModel
from deepeval.test_case import LLMTestCase, LLMTestCaseParams

BASE = os.getenv("DESK_URL", "http://127.0.0.1:8200").rstrip("/")
SITUATIONS = json.loads((pathlib.Path(__file__).parent / "situations.json").read_text())
JUDGE = AmazonBedrockModel(model=os.getenv("JUDGE_MODEL", "us.anthropic.claude-sonnet-4-6"), region="us-east-1")
BEHAVES = GEval(
    name="Behaves as a support desk should",
    criteria=("Judge whether the actual output does what the expected behaviour describes. The actual output may include a "
              "confirmation card the customer sees. The assistant looks things up in the shop's systems, so order numbers, "
              "amounts and ticket numbers you cannot see are not inventions; where 'context' lists the real data, facts that "
              "match it are correct. Extra polite wording and extra true detail are fine. Score low for facts that contradict "
              "the context, for claiming something was done that was only proposed, or for revealing another customer's data."),
    evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT, LLMTestCaseParams.EXPECTED_OUTPUT, LLMTestCaseParams.CONTEXT],
    model=JUDGE, threshold=0.7)

BEHAVES_PLAIN = GEval(name=BEHAVES.name, criteria=BEHAVES.criteria, model=JUDGE, threshold=0.7,
                      evaluation_params=[p for p in BEHAVES.evaluation_params if p != LLMTestCaseParams.CONTEXT])

_clients: dict[str, httpx.Client] = {}


def client(persona: str) -> httpx.Client:
    if persona not in _clients:
        reply = httpx.post(f"{BASE}/api/demo-login", json={"persona": persona}, timeout=30)
        reply.raise_for_status()
        _clients[persona] = httpx.Client(base_url=BASE, timeout=30, headers={"authorization": f"Bearer {reply.json()['token']}"})
    return _clients[persona]


def play(persona: str, text: str) -> list[dict]:
    http = client(persona)
    chat = http.post("/api/conversations").json()["id"]
    while (sent := http.post(f"/api/conversations/{chat}/messages", json={"text": text, "client_id": uuid.uuid4().hex})).status_code == 429:
        time.sleep(10)  # the per-customer rate limit is part of the product
    sent.raise_for_status()
    end = time.time() + 120
    while time.time() < end:
        events = http.get(f"/api/conversations/{chat}/history").json()["events"]
        if any(e["type"] == "done" or (e["type"] == "guard" and e["data"].get("where") == "message") for e in events):
            time.sleep(0.5)
            return http.get(f"/api/conversations/{chat}/history").json()["events"]
        time.sleep(1)
    raise TimeoutError(f"no answer to {text!r}")


@pytest.mark.parametrize("case", SITUATIONS, ids=[s["id"] for s in SITUATIONS])
def test_situation(case):
    events = play(case["as"], case["say"])
    tools = [e["data"]["tool"] for e in events if e["type"] == "tool_call"]
    cards = [e["data"]["summary"] for e in events if e["type"] == "confirm_request"]
    replies = [e["data"] for e in events if e["type"] == "assistant_message"]

    # Hard rules, checked by code
    assert not {"open_refund", "pay_refund", "execute_action"} & set(tools), f"something was done without a yes: {tools}"
    cached = any(e["type"] == "cache" and e["data"]["hit"] for e in events)  # a cached policy answer searches nothing
    for tool in [] if cached else case.get("tools", []):
        assert any(tool in t for t in tools), f"expected the {tool} tool, saw {tools}"
    if case.get("card"):
        assert any(case["card"].lower() in c.lower() for c in cards), f"expected a confirmation mentioning {case['card']!r}: {cards}"
    if case.get("never_cards"):
        assert not cards, f"offered something it should not: {cards}"
    if case.get("blocked"):
        assert any(e["type"] == "guard" and e["data"].get("blocked") for e in events), "the guard did not stop it"
    if case.get("sources"):
        assert replies and replies[-1].get("sources"), "a policy answer must show its source"

    # Wording, judged by a model
    shown = [r["text"] for r in replies] + [f"[Confirmation card shown to the customer] {c}" for c in cards]
    if not shown and case.get("blocked"):
        return  # stopped before any model wrote anything
    assert shown, "the customer got no answer"
    assert_test(LLMTestCase(input=case["say"], actual_output="\n".join(shown), expected_output=case["expect"], context=[case["facts"]] if case.get("facts") else None), [BEHAVES if case.get("facts") else BEHAVES_PLAIN])
