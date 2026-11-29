from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from ..database import DB
from ..models import Subscription
from ..security import CurrentUser
from ..services.discovery import active_schemes

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.get("")
def my_subscriptions(user: CurrentUser, db: DB):
    """'Subscribed categories' page."""
    subs = db.scalars(select(Subscription).where(Subscription.user_id == user.id).order_by(Subscription.id.desc())).all()
    return {"title": "Subscribed categories", "items": [
        {"id": s.id, "category_key": s.group.category_key, "category_name": s.group.category_name,
         "is_temporary": s.group.is_temporary, "region": s.group.region_key, "subscribed_at": s.created_at,
         "last_checked_at": s.group.last_checked_at,
         "active_schemes": len(active_schemes(db, s.group.category_key, s.group.region_key))} for s in subs]}


@router.delete("/{sub_id}")
def unsubscribe(sub_id: int, user: CurrentUser, db: DB):
    s = db.get(Subscription, sub_id)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Subscription not found")
    db.delete(s)
    db.commit()
    return {"message": "Unsubscribed"}
