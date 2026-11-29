from datetime import date, timedelta

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from ..database import DB
from ..models import CartItem, Scheme, Subscription
from ..schemas import CartIn
from ..security import CurrentUser
from ..services.discovery import active_schemes
from ..services.eligibility import build_profile, chance_score, evaluate_scheme
from ..services.results import card

router = APIRouter(prefix="/schemes", tags=["schemes"])


def _cart_ids(db, user) -> set:
    return set(db.scalars(select(CartItem.scheme_id).where(CartItem.user_id == user.id)))


@router.get("/overview")
def overview(user: CurrentUser, db: DB):
    """'Schemes' sidebar page: cart, upcoming, closing soon, newly added - all as card lists."""
    profile, cart_ids, today = build_profile(user), _cart_ids(db, user), date.today()
    pool: dict[int, Scheme] = {}
    for sub in db.scalars(select(Subscription).where(Subscription.user_id == user.id)):
        for s in active_schemes(db, sub.group.category_key, sub.group.region_key):
            if evaluate_scheme(s.eligibility, profile)["status"] != "ineligible":
                pool[s.id] = s

    def c(s):
        ev = evaluate_scheme(s.eligibility, profile)
        return card(s, *(chance_score(s, ev, profile) if ev["status"] == "eligible" else (None, None)), cart_ids=cart_ids)

    cart = [db.get(Scheme, i) for i in cart_ids]
    return {
        "cart": [c(s) for s in cart if s],
        "upcoming": [c(s) for s in pool.values() if s.status == "upcoming" or (s.opening_date and s.opening_date > today)],
        "closing_soon": [c(s) for s in sorted((s for s in pool.values() if s.last_date and today <= s.last_date <= today + timedelta(days=30)),
                                              key=lambda s: s.last_date)],
        "recently_added": [c(s) for s in sorted(pool.values(), key=lambda s: s.first_seen_at, reverse=True)[:6]],
    }


@router.post("/cart", status_code=201)
def add_to_cart(body: CartIn, user: CurrentUser, db: DB):
    if not db.get(Scheme, body.scheme_id):
        raise HTTPException(404, "Scheme not found")
    if not db.scalar(select(CartItem.id).where(CartItem.user_id == user.id, CartItem.scheme_id == body.scheme_id)):
        db.add(CartItem(user_id=user.id, scheme_id=body.scheme_id))
        db.commit()
    return {"message": "Added to scheme cart"}


@router.delete("/cart/{scheme_id}")
def remove_from_cart(scheme_id: int, user: CurrentUser, db: DB):
    item = db.scalar(select(CartItem).where(CartItem.user_id == user.id, CartItem.scheme_id == scheme_id))
    if item:
        db.delete(item)
        db.commit()
    return {"message": "Removed from scheme cart"}


@router.get("/{scheme_id}")
def scheme_detail(scheme_id: int, user: CurrentUser, db: DB):
    s = db.get(Scheme, scheme_id)
    if not s:
        raise HTTPException(404, "Scheme not found")
    profile = build_profile(user)
    ev = evaluate_scheme(s.eligibility, profile)
    pct, why = chance_score(s, ev, profile) if ev["status"] == "eligible" else (None, [])
    return {**card(s, pct, why, _cart_ids(db, user)), "eligibility_status": ev["status"],
            "unmet_requirements": ev["failed"], "missing_information": ev["missing"],
            "eligibility_rules": s.eligibility}
