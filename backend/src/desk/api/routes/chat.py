"""The customer's chat: messages, the live event stream and the Confirm button."""
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from desk import config
from desk.api import auth
from desk.api.deps import customer, own_conversation, user
from desk.api.schemas import Say
from desk.core import guard
from desk.storage import db, events, jobs, redisq

router = APIRouter()


@router.post("/api/conversations")
async def new_conversation(who: auth.User = Depends(customer)):
    cid = f"CH-{uuid.uuid4().hex[:16]}"
    async with db.shop(who.shop) as conn:
        await conn.execute("INSERT INTO conversations (id, shop_id, customer_id) VALUES (%s,%s,%s)", (cid, who.shop, who.id))
    return {"id": cid}


@router.get("/api/conversations/current")
async def current_conversation(who: auth.User = Depends(customer)):
    """The chat a person was asked into, so that coming back to the page shows their replies."""
    async with db.shop(who.shop) as conn:
        row = await db.one(conn, "SELECT conversation_id FROM tickets WHERE customer_id=%s AND status IN ('open','taken') "
                                 "ORDER BY created_at DESC LIMIT 1", (who.id,))
    return {"id": row["conversation_id"] if row else None}


@router.post("/api/conversations/{cid}/messages", status_code=202)
async def say(cid: str, body: Say, who: auth.User = Depends(customer)):
    await own_conversation(who, cid)
    if not await redisq.allow(f"chat:{who.shop}:{who.id}", config.RATE_PER_MINUTE, 60):
        raise HTTPException(429, "You're sending messages very fast. Wait a moment.")
    job_id = f"MS-{cid[-8:]}-{body.client_id}"
    async with db.shop(who.shop) as conn:
        known = await db.one(conn, "SELECT 1 FROM jobs WHERE id=%s", (job_id,))
    if not known:                                                       # the same message twice gives one answer
        await events.emit(who.shop, cid, "user_message", {"text": guard.redact(body.text)})
        await jobs.add(who.shop, cid, who.id, "message", {"text": guard.redact(body.text)}, job_id)
    return {"job": job_id}


@router.get("/api/conversations/{cid}/events")
async def stream(cid: str, request: Request, after: int = 0, who: auth.User = Depends(user)):
    await own_conversation(who, cid)

    async def send():
        last = after
        pubsub = redisq.client().pubsub()
        await pubsub.subscribe(redisq.channel(who.shop, cid))      # listen first, then replay, so nothing slips between
        try:
            yield ": hello\n\n"
            quiet = 0.0
            fresh = True
            while not await request.is_disconnected():
                if fresh:
                    for row in await events.history(who.shop, cid, last):
                        last = row["id"]
                        yield f"data: {json.dumps(row, default=str)}\n\n"
                    fresh = False
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if message:
                    fresh, quiet = True, 0.0
                    continue
                quiet += 1.0
                if quiet >= 10:                                    # keeps proxies from closing, and catches anything missed
                    fresh, quiet = True, 0.0
                    yield ": still here\n\n"
        finally:
            await pubsub.aclose()

    return StreamingResponse(send(), media_type="text/event-stream", headers={"cache-control": "no-cache", "x-accel-buffering": "no"})


@router.get("/api/conversations/{cid}/history")
async def past(cid: str, after: int = 0, who: auth.User = Depends(user)):
    await own_conversation(who, cid)
    return {"events": await events.history(who.shop, cid, after)}


@router.post("/api/actions/{action_id}/{choice}", status_code=202)
async def decide_action(action_id: str, choice: str, who: auth.User = Depends(customer)):
    if choice not in ("confirm", "cancel"):
        raise HTTPException(404)
    status = "confirmed" if choice == "confirm" else "cancelled"
    async with db.shop(who.shop) as conn:
        action = await db.one(conn, "UPDATE actions SET status=%s WHERE id=%s AND customer_id=%s AND status='proposed' RETURNING *",
                              (status, action_id, who.id))
    if not action:
        raise HTTPException(409, "This request is no longer waiting for an answer.")
    cid = action["conversation_id"]
    await events.emit(who.shop, cid, "action_update", {"id": action_id, "status": status})
    if choice == "confirm":
        await jobs.add(who.shop, cid, who.id, "confirm", {"action_id": action_id}, f"CF-{action_id}")
    else:
        await events.emit(who.shop, cid, "assistant_message", {"text": "No problem, I've left things as they are.", "sources": []})
    return {"status": status}
