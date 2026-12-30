"""The support desk: what is waiting, refund decisions and returned parcels."""
from fastapi import APIRouter, Depends, HTTPException

from desk.api import auth
from desk.api.deps import staff
from desk.api.schemas import Decision
from desk.domain.rules import money
from desk.storage import db, events, jobs, queries

router = APIRouter()


@router.get("/api/staff/queue")
async def staff_queue(who: auth.User = Depends(staff)):
    async with db.shop(who.shop) as conn:
        return await queries.staff_queue(conn)


@router.post("/api/staff/refunds/{refund_id}", status_code=202)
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


@router.post("/api/staff/returns/{action_id}/received", status_code=202)
async def return_received(action_id: str, who: auth.User = Depends(staff)):
    async with db.shop(who.shop) as conn:
        action = await db.one(conn, "UPDATE actions SET status='received' WHERE id=%s AND kind='return' AND status='awaiting_parcel' RETURNING *", (action_id,))
    if not action:
        raise HTTPException(409, "This return is not waiting for a parcel.")
    await jobs.add(who.shop, action["conversation_id"], action["customer_id"], "return_received", {"action_id": action_id}, f"RR-{action_id}")
    return {"status": "received"}
