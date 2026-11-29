from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from . import models  # noqa: F401  (register tables)
from .config import settings
from .constants import POPULAR_CATEGORIES
from .database import Base, SessionLocal, engine
from .models import Category
from .routers import admin, auth, categories, discover, notifications, profile, schemes, subscriptions, support
from .services.monitor import start_scheduler


def seed_categories() -> None:
    with SessionLocal() as db:
        have = {s for (s,) in db.execute(select(Category.slug))}
        for i, c in enumerate(POPULAR_CATEGORIES):
            if c["slug"] not in have:
                db.add(Category(sort_order=i, **c))
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    seed_categories()
    sched = start_scheduler() if settings.enable_scheduler else None
    yield
    if sched:
        sched.shutdown(wait=False)


app = FastAPI(title="SchemeGo API", version="1.0.0", lifespan=lifespan,
              description="Discover every government scheme you qualify for - live, personalised, and always up to date.")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

for r in (auth, profile, categories, discover, subscriptions, notifications, schemes, support, admin):
    app.include_router(r.router)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok", "app": settings.app_name}
