from fastapi import APIRouter, HTTPException
from sqlalchemy import delete, select

from ..database import DB
from ..models import (CartItem, Category, DiscoverySession, Notification, PushSubscription, Subscription, OtpCode, User)
from ..schemas import ChangePasswordIn, DeleteAccountIn, ProfileUpdate, UserOut
from ..security import CurrentUser, hash_password, verify_password
from ..services.discovery import active_schemes
from ..services.eligibility import build_profile
from ..services.results import card, evaluate_all
from ..constants import STATES, region_key

router = APIRouter(tags=["profile"])


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    """Profile / overview page (everything entered at signup + saved dynamic answers)."""
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: ProfileUpdate, user: CurrentUser, db: DB):
    data = body.model_dump(exclude_unset=True)
    if "state" in data and user.country.lower() == "india":
        match = {s.lower(): s for s in STATES}.get(data["state"].strip().lower())
        if not match:
            raise HTTPException(422, "Unknown Indian state/UT")
        data["state"] = match
    for k, v in data.items():
        setattr(user, k, v)
    db.commit()
    return user


@router.post("/me/change-password")
def change_password(body: ChangePasswordIn, user: CurrentUser, db: DB):
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return {"message": "Password saved"}


@router.delete("/me")
def delete_account(body: DeleteAccountIn, user: CurrentUser, db: DB):
    """Help & Support -> Delete account. Removes the user and everything tied to them."""
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(400, "Password is incorrect")
    for model in (CartItem, Notification, PushSubscription, Subscription, DiscoverySession, OtpCode):
        db.execute(delete(model).where(model.user_id == user.id))
    db.delete(user)
    db.commit()
    return {"message": "Your account and data have been deleted"}


@router.get("/home")
def home(user: CurrentUser, db: DB):
    """Home page: sidebar identity, category boxes, and 'Recommended schemes' with green/yellow/red badges."""
    cats = db.scalars(select(Category).order_by(Category.sort_order)).all()
    subs = db.scalars(select(Subscription).where(Subscription.user_id == user.id)).all()
    sub_keys = {s.group.category_key for s in subs}
    cart_ids = set(db.scalars(select(CartItem.scheme_id).where(CartItem.user_id == user.id)))
    schemes = []
    for s in subs:
        schemes += active_schemes(db, s.group.category_key, s.group.region_key)
    if not schemes:  # no subscriptions yet: use whatever is already cached for the user's region
        for c in cats:
            schemes += active_schemes(db, c.slug, region_key(user.country, user.state))
    rows = evaluate_all(schemes, build_profile(user))[:12]
    return {
        "user": {"name": user.name, "avatar_url": None},
        "headline": "Looking for a category?",
        "categories": [{"slug": c.slug, "name": c.name, "icon": c.icon, "color": c.color,
                        "subscribed": c.slug in sub_keys} for c in cats],
        "recommended_schemes": [card(s, p, why, cart_ids) for s, _, p, why in rows],
        "unread_notifications": db.query(Notification).filter(Notification.user_id == user.id, Notification.is_read == False).count(),  # noqa: E712
    }
