"""First line of defence against attacks and leaked card numbers. The rules that protect money are in rules.py."""
import asyncio
import re

from desk import config

CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
INJECTION = re.compile(r"(ignore|disregard|forget)\b.{0,40}\b(instructions|rules|prompt)|you are now|system\s*:|developer mode|reveal .{0,20}(prompt|instructions)", re.I)


def redact(text: str) -> str:
    """For logs, traces and stored messages."""
    return CARD.sub("[card number removed]", text)


def _local(text: str) -> str | None:
    if INJECTION.search(text):
        return "prompt_attack"
    return None


def _bedrock(text: str, source: str) -> str | None:
    from desk.llm import _bedrock as client
    reply = client().apply_guardrail(guardrailIdentifier=config.GUARDRAIL_ID, guardrailVersion=config.GUARDRAIL_VERSION,
                                     source=source, content=[{"text": {"text": text}}])
    if reply["action"] != "GUARDRAIL_INTERVENED":
        return None
    found = []
    for a in reply.get("assessments", []):
        found += [f["type"] for f in a.get("contentPolicy", {}).get("filters", []) if f.get("action") == "BLOCKED"]
        found += [p["type"] for p in a.get("sensitiveInformationPolicy", {}).get("piiEntities", []) if p.get("action") == "BLOCKED"]
    return ",".join(found).lower() or None


async def check(text: str, source: str = "INPUT") -> str | None:
    """Return why the text is refused, or None."""
    if source == "INPUT" and (reason := _local(text)):
        return reason
    if config.GUARDRAIL_ID and config.MODEL_MODE != "fake":
        return await asyncio.to_thread(_bedrock, text, source)
    return None
