"""Health, the demo sign-in and "who am I"."""
from fastapi import APIRouter, Depends, HTTPException, Request

from desk import config
from desk.api import auth
from desk.api.deps import user
from desk.api.schemas import Login
from desk.storage import db, redisq

router = APIRouter()


@router.get("/health")
@router.get("/api/health")
async def health():
    async with db.admin() as conn:
        await conn.execute("SELECT 1")
    await redisq.client().ping()
    return {"ok": True, "models": config.MODEL_MODE, "payments": config.PAYMENTS_MODE}


@router.get("/api/demo")
async def demo():
    return {"personas": [p for p in auth.PERSONAS if p in config.DEMO_PERSONAS], "payments": config.PAYMENTS_MODE}


@router.post("/api/demo-login")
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


@router.get("/api/me")
async def me(who: auth.User = Depends(user)):
    async with db.shop(who.shop) as conn:
        shop = await db.one(conn, "SELECT id, name, refund_limit_cents, return_window_days FROM shops WHERE id=%s", (who.shop,))
    return {"user": who.__dict__, "shop": shop}
