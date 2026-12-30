"""The models. Bedrock for real runs; a small rule-based stand-in for tests (MODEL_MODE=fake)."""
import asyncio
import functools
import hashlib
import json
import math
import re

import boto3

from desk import config


@functools.cache
def bedrock():
    from botocore.config import Config
    return boto3.client("bedrock-runtime", region_name=config.AWS_REGION,
                        config=Config(retries={"max_attempts": 6, "mode": "adaptive"}, read_timeout=90))


@functools.cache
def chat(kind: str):
    """`kind` is "router" (small, fast) or "agent" (stronger)."""
    if config.MODEL_MODE == "fake":
        from desk.llm.fake import FakeChat
        return FakeChat()
    from langchain_aws import ChatBedrockConverse
    model = config.ROUTER_MODEL if kind == "router" else config.AGENT_MODEL
    return ChatBedrockConverse(model=model, client=bedrock(), max_tokens=900, temperature=0)


def _fake_vector(text: str) -> list[float]:
    """Words hashed into 512 buckets: texts that share words end up close together."""
    vector = [0.0] * 512
    for word in re.findall(r"[a-z]{3,}", text.lower()):
        word = word.rstrip("s")
        if word in {"the", "and", "you", "can", "are", "for", "how", "what", "doe", "with", "your", "have"}:
            continue
        vector[int(hashlib.sha256(word.encode()).hexdigest(), 16) % 512] += 1.0
    length = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / length for v in vector]


def _titan(text: str) -> list[float]:
    body = json.dumps({"inputText": text[:8000], "dimensions": 512, "normalize": True})
    reply = bedrock().invoke_model(modelId=config.EMBED_MODEL, body=body)
    return json.loads(reply["body"].read())["embedding"]


async def embed(texts: list[str]) -> list[list[float]]:
    if config.MODEL_MODE == "fake":
        return [_fake_vector(t) for t in texts]
    return await asyncio.gather(*(asyncio.to_thread(_titan, t) for t in texts))


def text_of(message) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
