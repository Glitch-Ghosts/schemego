"""Live scheme discovery: web search -> AI structured extraction -> validated, de-duplicated DB rows."""
import hashlib
import re
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..constants import CORE_FIELDS, EDUCATION_LEVELS, FIELD_ALIASES
from ..models import FieldDefinition, Scheme, utcnow
from .ai import generate_json
from .search import ExternalServiceError, host_of, search_web

VALID_OPS = {"eq", "neq", "in", "not_in", "gte", "gt", "lte", "lt", "between", "is_true", "is_false"}
Q_TYPES = {"number", "boolean", "select", "text"}

PROMPT = """You are a meticulous government-scheme research analyst.
Today's date: <<TODAY>>. Country: <<COUNTRY>>. Region: <<STATE>>. Category of interest: "<<CATEGORY>>".

TASK: From ONLY the web search results below, extract every currently ACTIVE (or upcoming) government scheme, subsidy,
scholarship, grant, loan or benefit programme relevant to the category and applicable to residents of <<STATE>>
(national/central schemes + <<STATE>> state schemes). NEVER invent a scheme that the results do not support. Skip expired
schemes, plain news articles with no concrete scheme, and private/commercial offers. Return at most 12 schemes.

Return ONLY valid JSON of the form {"schemes":[ ... ]}. Each scheme:
{
 "name": str, "level": "central"|"state",
 "description": str (<=240 chars), "benefits": str (<=240 chars, include concrete amounts if stated),
 "benefit_tags": [str] chosen from ["cash_grant","scholarship","loan","interest_subsidy","capital_subsidy","tax_benefit","insurance","training","equipment","housing","pension","fee_waiver","market_support","other"],
 "exclusivity_group": str|null (same id for schemes that explicitly cannot be combined),
 "mutually_exclusive_with": [exact names of other schemes the sources say cannot be combined with this one],
 "official_link": str|null, "source_url": str (the search-result URL the facts came from),
 "status": "active"|"upcoming", "opening_date": "YYYY-MM-DD"|null, "last_date": "YYYY-MM-DD"|null,
 "competition_level": "low"|"medium"|"high" (how limited/competitive the seats or funds are),
 "quota_categories": subset of ["General","OBC","SC","ST","EWS"] that get reserved quota or priority,
 "eligibility": [condition, ...]
}
condition = {"field": snake_case_key, "op": eq|neq|in|not_in|gte|lte|between, "value": ..., "mandatory": true|false,
             "weight": 1-3, "note": short human text, "question": {"label": str, "type": "number"|"boolean"|"select"|"text", "options": [str], "unit": str|null}}

ELIGIBILITY RULES:
- For facts we ALREADY hold use EXACTLY these keys: age (years), annual_income (family income, INR/year), category (General/OBC/SC/ST/EWS),
  gender (Male/Female/Other), education (one of <<EDU>>; for a minimum qualification use op gte with one of those values), state (state name).
  Do NOT add a "question" for these.
- For ANY other requirement invent a short snake_case key (e.g. entrance_exam_rank, has_business_registration, land_holding_acres) and include a
  "question" a normal citizen can answer. Prefer boolean/number/select over text. Reuse an existing key when it means the same thing: <<KNOWN>>
- Money as plain INR numbers. "between" takes [min,max]. Booleans use op eq with true/false.
- mandatory=false only for preferences that raise selection chances but are not required.
- Only include conditions stated or clearly implied by the sources. No stated conditions -> empty list.

SEARCH RESULTS:
<<RESULTS>>
"""


def region_label(country: str, state: str) -> str:
    return f"{state}, {country}"


def _parse_date(v) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _url(v) -> str | None:
    v = (str(v).strip() if v else "")
    return v[:600] if v.startswith(("http://", "https://")) else None


def _field(raw: str) -> str:
    k = re.sub(r"[^a-z0-9]+", "_", raw.lower()).strip("_")[:60]
    return FIELD_ALIASES.get(k, k)


def clean_condition(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    field, op = _field(str(raw.get("field", ""))), str(raw.get("op", "")).lower()
    if not field or op not in VALID_OPS:
        return None
    value = raw.get("value")
    if op in ("is_true", "is_false"):
        op, value = "eq", op == "is_true"
    if op in ("in", "not_in") and not isinstance(value, list):
        value = [value]
    if op == "between" and not (isinstance(value, list) and len(value) == 2):
        return None
    if op in ("gte", "gt", "lte", "lt") and isinstance(value, (list, dict)):
        return None
    cond = {"field": field, "op": op, "value": value, "mandatory": bool(raw.get("mandatory", True)),
            "weight": max(1, min(3, int(raw.get("weight", 1) or 1))) if str(raw.get("weight", 1)).isdigit() else 1,
            "note": str(raw.get("note", ""))[:160]}
    if field not in CORE_FIELDS:
        q = raw.get("question") if isinstance(raw.get("question"), dict) else {}
        qtype = q.get("type") if q.get("type") in Q_TYPES else (
            "boolean" if isinstance(value, bool) else "number" if isinstance(value, (int, float)) else "text")
        opts = [str(o)[:60] for o in (q.get("options") or [])][:15] if qtype == "select" else []
        if qtype == "select" and not opts:
            qtype = "text"
        cond["question"] = {"label": str(q.get("label") or field.replace("_", " ").capitalize() + "?")[:200],
                            "type": qtype, "options": opts, "unit": (str(q["unit"])[:30] if q.get("unit") else None)}
    return cond


def clean_scheme(raw, today: date, result_urls: set, result_hosts: set) -> dict | None:
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("name", "")).strip()[:300]
    last_date = _parse_date(raw.get("last_date"))
    if len(name) < 3 or (last_date and last_date < today):
        return None
    link, src = _url(raw.get("official_link")), _url(raw.get("source_url"))
    verified = bool((link and (link in result_urls or host_of(link) in result_hosts)) or (src and src in result_urls))
    comp = raw.get("competition_level")
    return {
        "name": name,
        "level": "state" if raw.get("level") == "state" else "central",
        "description": str(raw.get("description", ""))[:600],
        "benefits": str(raw.get("benefits", ""))[:600],
        "benefit_tags": [str(t)[:30] for t in (raw.get("benefit_tags") or []) if t][:5],
        "exclusivity_group": (str(raw["exclusivity_group"])[:80] if raw.get("exclusivity_group") else None),
        "mutually_exclusive_with": [str(x)[:300] for x in (raw.get("mutually_exclusive_with") or [])][:10],
        "official_link": link or src, "source_url": src, "link_verified": verified,
        "status": "upcoming" if raw.get("status") == "upcoming" else "active",
        "opening_date": _parse_date(raw.get("opening_date")), "last_date": last_date,
        "competition_level": comp if comp in ("low", "medium", "high") else "medium",
        "quota_categories": [c for c in (raw.get("quota_categories") or []) if c in ("General", "OBC", "SC", "ST", "EWS")],
        "eligibility": [c for c in (clean_condition(x) for x in (raw.get("eligibility") or [])) if c],
    }


def fingerprint(name: str) -> str:
    return hashlib.sha1(re.sub(r"[^a-z0-9]", "", name.lower()).encode()).hexdigest()


def register_fields(db: Session, conditions: list[dict]) -> None:
    for c in conditions:
        q = c.get("question")
        if q and not db.get(FieldDefinition, c["field"]):
            db.add(FieldDefinition(key=c["field"], label=q["label"], type=q["type"], options=q["options"], unit=q["unit"]))
            db.flush()


def upsert_scheme(db: Session, category_key: str, region_key: str, data: dict) -> tuple[Scheme, bool]:
    fp = fingerprint(data["name"])
    s = db.scalar(select(Scheme).where(Scheme.category_key == category_key, Scheme.region_key == region_key, Scheme.fingerprint == fp))
    is_new = s is None
    if is_new:
        s = Scheme(category_key=category_key, region_key=region_key, fingerprint=fp)
        db.add(s)
    for k, v in data.items():
        setattr(s, k, v)
    s.is_active, s.last_seen_at = True, utcnow()
    register_fields(db, data["eligibility"])
    db.flush()
    return s, is_new


def active_schemes(db: Session, category_key: str, region_key: str) -> list[Scheme]:
    today = date.today()
    rows = db.scalars(select(Scheme).where(Scheme.category_key == category_key, Scheme.region_key == region_key, Scheme.is_active == True)).all()  # noqa: E712
    return [s for s in rows if not s.last_date or s.last_date >= today]


async def discover(db: Session, *, category_key: str, category_name: str, region_key: str, state: str, country: str,
                   force: bool = False) -> tuple[list[Scheme], list[Scheme]]:
    """-> (all active schemes, newly-found schemes). Uses DB cache unless stale/forced."""
    existing = active_schemes(db, category_key, region_key)
    if existing and not force:
        newest = max(s.last_seen_at for s in existing)
        if utcnow() - newest < timedelta(hours=settings.discovery_cache_hours):
            return existing, []

    year = date.today().year
    queries = [
        f"{category_name} government schemes subsidies {state} {country} {year} eligibility benefits apply",
        f"{category_name} central government scheme {country} official portal eligibility last date",
    ]
    try:
        results = await search_web(queries)
        if not results:
            raise ExternalServiceError("Web search returned no results")
        known = [k for (k,) in db.execute(select(FieldDefinition.key).limit(80))]
        blob = "\n\n".join(f"[{i + 1}] {r['title']}\nURL: {r['url']}\n{r['content']}" for i, r in enumerate(results))
        prompt = (PROMPT.replace("<<TODAY>>", date.today().isoformat()).replace("<<COUNTRY>>", country)
                  .replace("<<STATE>>", state).replace("<<CATEGORY>>", category_name)
                  .replace("<<EDU>>", ", ".join(EDUCATION_LEVELS)).replace("<<KNOWN>>", ", ".join(known) or "(none yet)")
                  .replace("<<RESULTS>>", blob))
        data = await generate_json(prompt)
    except ExternalServiceError:
        if existing:  # degrade gracefully: serve last known schemes
            return existing, []
        raise

    items = data.get("schemes", []) if isinstance(data, dict) else data
    urls, hosts = {r["url"] for r in results}, {host_of(r["url"]) for r in results}
    new: list[Scheme] = []
    for raw in items or []:
        cleaned = clean_scheme(raw, date.today(), urls, hosts)
        if cleaned:
            scheme, is_new = upsert_scheme(db, category_key, region_key, cleaned)
            if is_new:
                new.append(scheme)
    db.commit()
    return active_schemes(db, category_key, region_key), new
