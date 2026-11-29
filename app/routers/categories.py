from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from ..constants import EDUCATION_LEVELS, GENDERS, SIGNUP_STEPS, SOCIAL_CATEGORIES, STATES, region_key
from ..database import DB
from ..models import CartItem, Category
from ..security import CurrentUser
from ..services.discovery import active_schemes
from ..services.eligibility import build_profile
from ..services.results import build_results, card

router = APIRouter(tags=["categories"])


@router.get("/meta/options")
def options():
    """Public dropdown values + the 5-6 signup page groupings."""
    return {"states": STATES, "categories": SOCIAL_CATEGORIES, "education_levels": EDUCATION_LEVELS,
            "genders": GENDERS, "signup_steps": SIGNUP_STEPS}


@router.get("/categories")
def list_categories(db: DB):
    return [{"slug": c.slug, "name": c.name, "icon": c.icon, "color": c.color}
            for c in db.scalars(select(Category).order_by(Category.sort_order))]


@router.get("/categories/{slug}/schemes")
def category_schemes(slug: str, user: CurrentUser, db: DB):
    """Cached schemes for a category page (cards + Recommended section). Use POST /discover to refresh/ask questions."""
    cat = db.scalar(select(Category).where(Category.slug == slug))
    if not cat:
        raise HTTPException(404, "Category not found")
    cart_ids = set(db.scalars(select(CartItem.scheme_id).where(CartItem.user_id == user.id)))
    schemes = active_schemes(db, cat.slug, region_key(user.country, user.state))
    return {"title": cat.name, "needs_discovery": not schemes,
            "schemes": [card(s, cart_ids=cart_ids) for s in schemes],
            "recommended": build_results(schemes, build_profile(user), cart_ids)}
