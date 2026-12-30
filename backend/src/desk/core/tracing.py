"""Traces go to Langfuse when its keys are set. Card numbers are removed first."""
import functools
import logging
import os

from desk.core.guard import redact

log = logging.getLogger("desk")


def _mask(data, **_):
    if isinstance(data, str):
        return redact(data)
    if isinstance(data, dict):
        return {k: _mask(v) for k, v in data.items()}
    if isinstance(data, list):
        return [_mask(v) for v in data]
    return data


@functools.cache
def _handler():
    if not (os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")):
        return None
    try:
        from langfuse import Langfuse
        from langfuse.langchain import CallbackHandler
        Langfuse(mask=_mask)
        return CallbackHandler()
    except Exception:
        log.warning("Langfuse is off", exc_info=True)
        return None


def config_for(conversation: str, shop: str) -> dict:
    handler = _handler()
    if not handler:
        return {}
    return {"callbacks": [handler], "metadata": {"langfuse_session_id": conversation, "langfuse_tags": [shop]}}
