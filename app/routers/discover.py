from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from ..constants import CORE_FIELDS, region_key, slugify
from ..database import DB
from ..models import CartItem, Category, DiscoverySession, FieldDefinition, Subscription, UserGroup, new_id
from ..schemas import AnswersIn, DiscoverIn
from ..security import CurrentUser
from ..services.discovery import active_schemes, discover
from ..services.eligibility import build_profile, coerce_answer, collect_questions
from ..services.results import build_results, card
from ..services.search import ExternalServiceError

router = APIRouter(prefix="/discover", tags=["discovery"])


def _registry(db) -> dict:
    return {f.key: {"label": f.label, "type": f.type, "options": f.options, "unit": f.unit}
            for f in db.scalars(select(FieldDefinition))}


def _own_session(db, sid: str, user) -> DiscoverySession:
    s = db.get(DiscoverySession, sid)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Discovery session not found")
    return s


def _payload(db, user, sess: DiscoverySession, schemes, with_preview: bool = False) -> dict:
    profile = build_profile(user, sess.answers)
    questions = collect_questions(schemes, profile, _registry(db))
    cart_ids = set(db.scalars(select(CartItem.scheme_id).where(CartItem.user_id == user.id)))
    out = {
        "session_id": sess.id,
        "category": {"key": sess.category_key, "name": sess.category_name, "is_temporary": sess.is_temporary},
        "region": sess.region_key, "schemes_found": len(schemes),
        "needs_input": bool(questions), "questions": questions,   # ONLY missing, de-duplicated questions
        "results": build_results(schemes, profile, cart_ids),
    }
    if with_preview:
        out["schemes_preview"] = [card(s, cart_ids=cart_ids) for s in schemes]
    return out


@router.post("")
async def start(body: DiscoverIn, user: CurrentUser, db: DB):
    """Click a category OR search any keyword (-> temporary category). Runs live discovery and returns missing questions."""
    if body.category_slug:
        cat = db.scalar(select(Category).where(Category.slug == body.category_slug))
        if not cat:
            raise HTTPException(404, "Category not found")
        key, name, temp = cat.slug, cat.name, False
    else:
        q = body.query.strip()
        cat = db.scalar(select(Category).where(func.lower(Category.name) == q.lower()))
        key, name, temp = (cat.slug, cat.name, False) if cat else (slugify(q), q, True)
    region = region_key(user.country, user.state)
    try:
        schemes, _ = await discover(db, category_key=key, category_name=name, region_key=region,
                                    state=user.state, country=user.country, force=body.force_refresh)
    except ExternalServiceError as e:
        import logging
        logging.getLogger("uvicorn.error").error("Discovery failed: %s", e)
        raise HTTPException(503, f"Live discovery unavailable: {e}")
    sess = DiscoverySession(id=new_id(), user_id=user.id, category_key=key, category_name=name,
                            is_temporary=temp, region_key=region, answers={})
    db.add(sess)
    db.commit()
    return _payload(db, user, sess, schemes, with_preview=True)


@router.post("/{session_id}/answers")
def answer(session_id: str, body: AnswersIn, user: CurrentUser, db: DB):
    """Submit answers to the dynamic questions. Returns remaining questions + full results so far."""
    sess = _own_session(db, session_id, user)
    registry, clean = _registry(db), {}
    for key, val in body.answers.items():
        spec = CORE_FIELDS.get(key) or registry.get(key)
        if not spec:
            raise HTTPException(422, f"Unknown question key '{key}'")
        try:
            clean[key] = coerce_answer(spec, val)
        except ValueError as e:
            raise HTTPException(422, f"'{key}' {e}")
    sess.answers = {**sess.answers, **clean}
    db.commit()
    return _payload(db, user, sess, active_schemes(db, sess.category_key, sess.region_key))


@router.get("/{session_id}/results")
def results(session_id: str, user: CurrentUser, db: DB):
    sess = _own_session(db, session_id, user)
    return _payload(db, user, sess, active_schemes(db, sess.category_key, sess.region_key))


@router.post("/{session_id}/subscribe", status_code=201)
def subscribe(session_id: str, user: CurrentUser, db: DB):
    """'Subscribe to this Criteria': persist answers to profile + join the category/region user group."""
    sess = _own_session(db, session_id, user)
    user.extra_profile = {**(user.extra_profile or {}),
                          **{k: v for k, v in sess.answers.items() if k not in CORE_FIELDS}}
    group = db.scalar(select(UserGroup).where(UserGroup.category_key == sess.category_key,
                                              UserGroup.region_key == sess.region_key))
    if not group:
        group = UserGroup(category_key=sess.category_key, category_name=sess.category_name, is_temporary=sess.is_temporary,
                          country=user.country, state=user.state, region_key=sess.region_key)
        db.add(group)
        db.flush()
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id, Subscription.group_id == group.id))
    if not sub:
        db.add(Subscription(user_id=user.id, group_id=group.id))
    db.commit()
    members = db.scalar(select(func.count()).select_from(Subscription).where(Subscription.group_id == group.id))
    return {"message": f"Subscribed to {group.category_name}. We'll alert you when new schemes appear.",
            "group_id": group.id, "group_members": members}
