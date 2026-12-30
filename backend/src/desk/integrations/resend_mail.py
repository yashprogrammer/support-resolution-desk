"""Send one email through Resend (https://resend.com)."""
import httpx

from desk import config


async def send(to: str, subject: str, text: str, key: str) -> str:
    """Returns Resend's id. `key` makes a repeat of the same mail a no-op on their side."""
    if config.MAIL_MODE == "fake":
        return f"fake-{key}"
    async with httpx.AsyncClient(timeout=15) as http:
        reply = await http.post("https://api.resend.com/emails", json={"from": config.MAIL_FROM, "to": [to], "subject": subject, "text": text},
                                headers={"authorization": f"Bearer {config.RESEND_API_KEY}", "idempotency-key": key})
    if reply.status_code >= 300:
        raise RuntimeError(f"Resend answered {reply.status_code}: {reply.text[:200]}")
    return reply.json()["id"]
