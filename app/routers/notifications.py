from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select, update

from ..config import settings
from ..database import DB
from ..models import Notification, PushSubscription, Scheme
from ..schemas import PushSubIn
from ..security import CurrentUser

router = APIRouter(tags=["notifications"])


@router.get("/notifications")
def list_notifications(user: CurrentUser, db: DB, unread_only: bool = False):
    q = select(Notification).where(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(100)
    if unread_only:
        q = q.where(Notification.is_read == False)  # noqa: E712
    items = []
    for n in db.scalars(q):
        s = db.get(Scheme, n.scheme_id) if n.scheme_id else None
        items.append({"id": n.id, "title": n.title, "message": n.message, "is_read": n.is_read, "created_at": n.created_at,
                      "last_date_to_apply": n.last_date,
                      "scheme": s and {"id": s.id, "name": s.name, "benefits": s.benefits, "official_link": s.official_link,
                                       "opening_date": s.opening_date, "last_date": s.last_date}})
    return {"title": "Notifications", "items": items}


@router.get("/notifications/unread-count")
def unread_count(user: CurrentUser, db: DB):
    return {"count": db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == user.id, Notification.is_read == False))}  # noqa: E712


@router.post("/notifications/read-all")
def read_all(user: CurrentUser, db: DB):
    db.execute(update(Notification).where(Notification.user_id == user.id).values(is_read=True))
    db.commit()
    return {"message": "All notifications marked as read"}


@router.post("/notifications/{nid}/read")
def read_one(nid: int, user: CurrentUser, db: DB):
    n = db.get(Notification, nid)
    if not n or n.user_id != user.id:
        raise HTTPException(404, "Notification not found")
    n.is_read = True
    db.commit()
    return {"message": "Marked as read"}


@router.get("/push/vapid-public-key")
def vapid_key():
    return {"public_key": settings.vapid_public_key or None}


@router.post("/push/subscribe", status_code=201)
def push_subscribe(body: PushSubIn, user: CurrentUser, db: DB):
    """Frontend sends the browser PushSubscription JSON here after the user allows notifications."""
    existing = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if existing:
        existing.user_id, existing.p256dh, existing.auth = user.id, body.keys.p256dh, body.keys.auth
    else:
        db.add(PushSubscription(user_id=user.id, endpoint=body.endpoint, p256dh=body.keys.p256dh, auth=body.keys.auth))
    db.commit()
    return {"message": "Push notifications enabled"}
