"""The customer's orders, with what happened to their money."""
from fastapi import APIRouter, Depends

from desk.api import auth
from desk.api.deps import customer
from desk.storage import db, queries

router = APIRouter()


@router.get("/api/orders")
async def orders(who: auth.User = Depends(customer)):
    async with db.shop(who.shop) as conn:
        return await queries.orders_of(conn, who.id)
