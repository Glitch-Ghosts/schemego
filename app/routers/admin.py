from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select

from ..database import DB
from ..models import Subscription, UserGroup
from ..schemas import SimulateIn
from ..security import require_admin
from ..services.discovery import clean_scheme, upsert_scheme
from ..services.monitor import run_monitor
from ..services.notifications import notify_group_new_schemes

router = APIRouter(prefix="/admin", tags=["admin (demo)"], dependencies=[Depends(require_admin)])


@router.get("/groups")
def groups(db: DB):
    rows = db.execute(select(UserGroup, func.count(Subscription.id)).outerjoin(Subscription).group_by(UserGroup.id)).all()
    return [{"group_id": g.id, "category": g.category_name, "region": g.region_key, "members": n,
             "last_checked_at": g.last_checked_at} for g, n in rows]


@router.post("/run-monitor")
async def trigger_monitor(db: DB, group_id: int | None = None, force: bool = True):
    """Manual trigger for the periodic job: live re-search of subscribed groups + alerts for new schemes."""
    return {"results": await run_monitor(db, group_id=group_id, force=force)}


@router.post("/simulate-new-scheme")
def simulate(body: SimulateIn, db: DB):
    """Live-demo helper: inject a 'newly announced' scheme into a group and fire real alerts to matching members."""
    q = select(UserGroup).where(UserGroup.category_key == body.category_key)
    if body.region_key:
        q = q.where(UserGroup.region_key == body.region_key)
    group = db.scalars(q).first()
    if not group:
        raise HTTPException(404, "No user group for that category/region")
    from datetime import date
    cleaned = clean_scheme(body.scheme, date.today(), set(), set())
    if not cleaned:
        raise HTTPException(422, "Invalid or expired scheme payload")
    scheme, is_new = upsert_scheme(db, group.category_key, group.region_key, cleaned)
    db.commit()
    return {"scheme_id": scheme.id, "was_new": is_new, **notify_group_new_schemes(db, group, [scheme] if is_new else [])}
