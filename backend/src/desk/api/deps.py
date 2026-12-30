"""Who is calling, and what may they see."""
import jwt
from fastapi import Depends, Header, HTTPException

from desk.api import auth
from desk.storage import db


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


async def own_conversation(who: auth.User, cid: str) -> None:
    async with db.shop(who.shop) as conn:
        row = await db.one(conn, "SELECT customer_id FROM conversations WHERE id=%s", (cid,))
    if not row or (who.role == "customer" and row["customer_id"] != who.id):
        raise HTTPException(404, "No such chat.")
