"""A person takes over a chat. While a ticket is 'taken' the worker leaves the customer's messages to them."""
from fastapi import APIRouter, Depends, HTTPException

from desk.api import auth
from desk.api.deps import staff
from desk.api.schemas import Say
from desk.core import guard
from desk.storage import db, events, jobs

router = APIRouter()


def first_name(who: auth.User) -> str:
    return who.name.split()[0]


async def move_ticket(who: auth.User, ticket_id: str, to: str, allowed: tuple[str, ...], refusal: str) -> dict:
    async with db.shop(who.shop) as conn:
        row = await db.one(conn, "UPDATE tickets SET status=%s WHERE id=%s AND status = ANY(%s) RETURNING *",
                           (to, ticket_id, list(allowed)))
    if not row:
        raise HTTPException(409, refusal)
    return row


@router.post("/api/staff/tickets/{ticket_id}/take")
async def take_ticket(ticket_id: str, who: auth.User = Depends(staff)):
    ticket = await move_ticket(who, ticket_id, "taken", ("open",), "This chat has already been taken.")
    await events.emit(who.shop, ticket["conversation_id"], "handover", {"state": "joined", "by": first_name(who)})
    return {"status": "taken"}


@router.post("/api/staff/tickets/{ticket_id}/reply", status_code=202)
async def reply_to_ticket(ticket_id: str, body: Say, who: auth.User = Depends(staff)):
    async with db.shop(who.shop) as conn:
        ticket = await db.one(conn, "SELECT * FROM tickets WHERE id=%s AND status='taken'", (ticket_id,))
        job_id = f"SR-{ticket_id}-{body.client_id}"
        known = await db.one(conn, "SELECT 1 FROM jobs WHERE id=%s", (job_id,))
    if not ticket:
        raise HTTPException(409, "Take over the chat before replying.")
    if not known:
        said = {"text": guard.redact(body.text), "by": first_name(who)}
        await events.emit(who.shop, ticket["conversation_id"], "staff_message", said)
        await jobs.add(who.shop, ticket["conversation_id"], ticket["customer_id"], "staff_reply", said, job_id)
    return {"job": job_id}


@router.post("/api/staff/tickets/{ticket_id}/close")
async def close_ticket(ticket_id: str, who: auth.User = Depends(staff)):
    ticket = await move_ticket(who, ticket_id, "closed", ("open", "taken"), "This ticket is already closed.")
    await events.emit(who.shop, ticket["conversation_id"], "handover", {"state": "left", "by": first_name(who)})
    return {"status": "closed"}
