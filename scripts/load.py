"""A small load test: many chats at once through the real queue, workers, tools and database.

    RATE_PER_MINUTE=100000 DAILY_MODEL_BUDGET=1000000 uv run --project backend python scripts/dev.py --fake
    uv run --project backend python scripts/load.py --chats 100 --at-once 20

It uses the pretend model, so the numbers measure this system, not Bedrock.
"""
import argparse
import asyncio
import statistics
import time
import uuid

import httpx

MESSAGES = ["Where is my order NW-1002?", "What is your return policy?", "Where is my order NW-1006?", "How long does shipping take?"]


async def one_chat(http: httpx.AsyncClient, n: int) -> tuple[float, int]:
    chat = (await http.post("/api/conversations")).raise_for_status().json()["id"]
    body = {"text": MESSAGES[n % len(MESSAGES)], "client_id": uuid.uuid4().hex}
    started = time.perf_counter()
    for _ in range(2):  # send twice, as a flaky network would: there must still be one answer
        (await http.post(f"/api/conversations/{chat}/messages", json=body)).raise_for_status()
    while time.perf_counter() - started < 60:
        events = (await http.get(f"/api/conversations/{chat}/history")).raise_for_status().json()["events"]
        if any(e["type"] == "done" for e in events):
            return time.perf_counter() - started, sum(e["type"] == "assistant_message" for e in events)
        await asyncio.sleep(0.1)
    return float("inf"), 0


async def main(args) -> None:
    async with httpx.AsyncClient(base_url=args.url, timeout=60) as http:
        token = (await http.post("/api/demo-login", json={"persona": "maya"})).raise_for_status().json()["token"]
        http.headers["authorization"] = f"Bearer {token}"
        gate = asyncio.Semaphore(args.at_once)

        async def limited(n):
            async with gate:
                return await one_chat(http, n)

        started = time.perf_counter()
        results = await asyncio.gather(*(limited(n) for n in range(args.chats)))
        took = time.perf_counter() - started
    seconds = sorted(s for s, _ in results)
    unanswered = sum(1 for _, answers in results if answers == 0)
    doubled = sum(1 for _, answers in results if answers > 1)
    print(f"{args.chats} chats, {args.at_once} at once, {took:.1f}s ({args.chats / took:.1f} answers/s)")
    print(f"time to answer: median {statistics.median(seconds):.2f}s, 95th {seconds[int(len(seconds) * 0.95) - 1]:.2f}s, worst {seconds[-1]:.2f}s")
    print(f"unanswered: {unanswered}, answered twice: {doubled}")
    raise SystemExit(1 if unanswered or doubled else 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8200")
    parser.add_argument("--chats", type=int, default=100)
    parser.add_argument("--at-once", type=int, default=20)
    asyncio.run(main(parser.parse_args()))
