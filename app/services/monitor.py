import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import SessionLocal
from ..models import Subscription, UserGroup, utcnow
from .discovery import discover
from .notifications import notify_group_new_schemes
from .search import ExternalServiceError

log = logging.getLogger("schemego")


async def run_monitor(db: Session, group_id: int | None = None, force: bool = True) -> list[dict]:
    """Re-run live discovery for subscribed groups; alert eligible members about NEW schemes."""
    q = select(UserGroup).where(UserGroup.id.in_(select(Subscription.group_id).distinct()))
    if group_id:
        q = q.where(UserGroup.id == group_id)
    summary = []
    for g in db.scalars(q).all():
        try:
            _, new = await discover(db, category_key=g.category_key, category_name=g.category_name,
                                    region_key=g.region_key, state=g.state, country=g.country, force=force)
            g.last_checked_at = utcnow()
            db.commit()
            summary.append({"group_id": g.id, "category": g.category_name, "region": g.region_key,
                            **notify_group_new_schemes(db, g, new)})
        except ExternalServiceError as e:
            log.error("Monitor failed for group %s: %s", g.id, e)
            summary.append({"group_id": g.id, "category": g.category_name, "error": str(e)})
    return summary


async def _job() -> None:
    with SessionLocal() as db:
        await run_monitor(db, force=True)


def start_scheduler() -> AsyncIOScheduler:
    sched = AsyncIOScheduler()
    sched.add_job(_job, "interval", hours=settings.monitor_interval_hours, id="monitor", max_instances=1, coalesce=True)
    sched.start()
    return sched
