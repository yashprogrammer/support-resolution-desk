"""The web API.  `python -m desk.api`"""
import contextlib
import json
import logging
import uuid

import jwt
import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from desk import auth, config, db, events, guard, jobs, redisq, seed
from desk.rules import money

log = logging.getLogger("desk")


@contextlib.asynccontextmanager
async def lifespan(_app):
    await seed.seed()
    await redisq.ensure_group()
    with contextlib.suppress(Exception):
        await redisq.ensure_index()
    yield
    await db.close()


app = FastAPI(title="Support resolution desk", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")


async def user(authorization: str = Header("")) -> auth.User:
    try:
        return await auth.verify(authorization.removeprefix("Bearer ").strip())
    except (jwt.PyJWTError, KeyError) as error:
        raise HTTPException(401, "Please sign in again.") from error


async def customer(who: auth.User = Depends(user)) -> auth.User:
    if who.role != "customer":
        raise HTTPException(403, "For customers only.")
    return who


async def staff(who: auth.User = Depends(user)) -> auth.User:
    if who.role != "staff":
        raise HTTPException(403, "For support staff only.")
    return who


class Login(BaseModel):
    persona: str


class Say(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    client_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$")


class Decision(BaseModel):
    approve: bool


@app.get("/health")
@app.get("/api/health")
async def health():
    async with db.admin() as conn:
        await conn.execute("SELECT 1")
    await redisq.client().ping()
    return {"ok": True, "models": config.MODEL_MODE, "payments": config.PAYMENTS_MODE}


@app.get("/api/demo")
async def demo():
    return {"personas": [p for p in auth.PERSONAS if p in config.DEMO_PERSONAS], "payments": config.PAYMENTS_MODE}


@app.post("/api/demo-login")
async def demo_login(body: Login, request: Request):
    # The caller can write anything at the start of this header; CloudFront and the load balancer add to the end.
    hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    ip = hops[-2] if len(hops) > 1 else (hops[0] if hops else request.client.host)
    if not await redisq.allow(f"login:{ip}", 30, 60):
        raise HTTPException(429, "Too many sign-ins. Wait a minute.")
    if body.persona not in auth.PERSONAS or body.persona not in config.DEMO_PERSONAS:
        raise HTTPException(404, "No such demo user.")
    token = await auth.demo_login(body.persona)
    who = await auth.verify(token)
    return {"token": token, "user": who.__dict__}


@app.get("/api/me")
async def me(who: auth.User = Depends(user)):
    async with db.shop(who.shop) as conn:
        shop = await db.one(conn, "SELECT id, name, refund_limit_cents, return_window_days FROM shops WHERE id=%s", (who.shop,))
    return {"user": who.__dict__, "shop": shop}


@app.get("/api/orders")
async def orders(who: auth.User = Depends(customer)):
    async with db.shop(who.shop) as conn:
        rows = await db.all_(conn, "SELECT id, status, total_cents, address, placed_at, delivered_at FROM orders WHERE customer_id=%s ORDER BY id", (who.id,))
        for row in rows:
            row["items"] = await db.all_(conn, "SELECT sku, name, qty, price_cents FROM order_items WHERE order_id=%s ORDER BY id", (row["id"],))
        notes = await db.all_(conn, "SELECT text, created_at FROM notifications WHERE customer_id=%s ORDER BY id DESC LIMIT 5", (who.id,))
    return {"orders": rows, "notifications": notes}


@app.post("/api/conversations")
async def new_conversation(who: auth.User = Depends(customer)):
    cid = f"CH-{uuid.uuid4().hex[:16]}"
    async with db.shop(who.shop) as conn:
        await conn.execute("INSERT INTO conversations (id, shop_id, customer_id) VALUES (%s,%s,%s)", (cid, who.shop, who.id))
    return {"id": cid}


async def own_conversation(who: auth.User, cid: str) -> None:
    async with db.shop(who.shop) as conn:
        row = await db.one(conn, "SELECT customer_id FROM conversations WHERE id=%s", (cid,))
    if not row or (who.role == "customer" and row["customer_id"] != who.id):
        raise HTTPException(404, "No such chat.")


@app.post("/api/conversations/{cid}/messages", status_code=202)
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


@app.get("/api/conversations/{cid}/events")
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


@app.get("/api/conversations/{cid}/history")
async def past(cid: str, after: int = 0, who: auth.User = Depends(user)):
    await own_conversation(who, cid)
    return {"events": await events.history(who.shop, cid, after)}


@app.post("/api/actions/{action_id}/{choice}", status_code=202)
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


@app.get("/api/staff/queue")
async def staff_queue(who: auth.User = Depends(staff)):
    async with db.shop(who.shop) as conn:
        refunds = await db.all_(conn, """SELECT r.id, r.order_id, r.amount_cents, r.reason, r.status, r.created_at, r.conversation_id,
                   r.decided_by, c.name AS customer, o.status AS order_status, o.total_cents, o.delivered_at, a.summary,
                   (SELECT count(*) FROM refunds p WHERE p.customer_id=r.customer_id AND p.status='paid') AS past_refunds
            FROM refunds r JOIN customers c ON c.id=r.customer_id JOIN orders o ON o.id=r.order_id JOIN actions a ON a.id=r.action_id
            ORDER BY (r.status='pending_approval') DESC, r.created_at DESC LIMIT 30""")
        returns = await db.all_(conn, """SELECT a.id, a.order_id, a.summary, a.conversation_id, a.created_at, c.name AS customer
            FROM actions a JOIN customers c ON c.id=a.customer_id WHERE a.kind='return' AND a.status='awaiting_parcel' ORDER BY a.created_at""")
        tickets = await db.all_(conn, """SELECT t.id, t.summary, t.conversation_id, t.created_at, c.name AS customer
            FROM tickets t JOIN customers c ON c.id=t.customer_id WHERE t.status='open' ORDER BY t.created_at DESC LIMIT 20""")
    return {"refunds": refunds, "returns": returns, "tickets": tickets}


@app.post("/api/staff/refunds/{refund_id}", status_code=202)
async def decide_refund(refund_id: str, body: Decision, who: auth.User = Depends(staff)):
    status = "approved" if body.approve else "rejected"
    async with db.shop(who.shop) as conn:
        row = await db.one(conn, "UPDATE refunds SET status=%s, decided_by=%s WHERE id=%s AND status='pending_approval' RETURNING *",
                           (status, who.name, refund_id))
    if not row:
        raise HTTPException(409, "Someone has already decided this one.")
    await events.emit(who.shop, row["conversation_id"], "approval",
                      {"refund_id": refund_id, "status": status, "amount": money(row["amount_cents"]), "by": who.name})
    await jobs.add(who.shop, row["conversation_id"], row["customer_id"], "refund_decision", {"refund_id": refund_id}, f"RD-{refund_id}")
    return {"status": status}


@app.post("/api/staff/returns/{action_id}/received", status_code=202)
async def return_received(action_id: str, who: auth.User = Depends(staff)):
    async with db.shop(who.shop) as conn:
        action = await db.one(conn, "UPDATE actions SET status='received' WHERE id=%s AND kind='return' AND status='awaiting_parcel' RETURNING *", (action_id,))
    if not action:
        raise HTTPException(409, "This return is not waiting for a parcel.")
    await jobs.add(who.shop, action["conversation_id"], action["customer_id"], "return_received", {"action_id": action_id}, f"RR-{action_id}")
    return {"status": "received"}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    uvicorn.run(app, host="0.0.0.0", port=int(config.env("PORT", "8200")), log_level="warning")
