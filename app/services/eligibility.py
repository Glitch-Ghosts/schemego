"""Deterministic eligibility engine. NO AI in here: same profile + same rules => same answer."""
from typing import Any

from ..constants import CORE_FIELDS, EDUCATION_LEVELS

EDU_RANK = {lvl.lower(): float(i) for i, lvl in enumerate(EDUCATION_LEVELS)}
_TRUE, _FALSE = {"true", "yes", "y"}, {"false", "no", "n"}
_SKIP = "skip"


def norm(field: str, v: Any):
    """Normalise a value so comparisons are type-safe (numbers->float, yes/no->bool, education->rank)."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    if field == "education":
        return float(v) if isinstance(v, (int, float)) else EDU_RANK.get(str(v).strip().lower())
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lower()
    try:
        return float(s.replace(",", ""))
    except ValueError:
        pass
    return True if s in _TRUE else False if s in _FALSE else s


def build_profile(user, answers: dict | None = None) -> dict:
    """Merge profile facts: saved dynamic answers < signup facts < (temporary) session answers."""
    core = {k: getattr(user, k) for k in CORE_FIELDS if getattr(user, k, None) not in (None, "")}
    return {**(user.extra_profile or {}), **core, **(answers or {})}


def evaluate_condition(cond: dict, profile: dict):
    """-> (True|False|None(unknown)|'skip'(unverifiable rule), comfort 0..1)"""
    field, op, exp = cond["field"], cond["op"], cond.get("value")
    a = norm(field, profile.get(field))
    if a is None:
        return None, 0.0
    if op in ("in", "not_in"):
        pool = [norm(field, x) for x in (exp if isinstance(exp, list) else [exp])]
        ok = (a in pool) if op == "in" else (a not in pool)
        return ok, (0.75 if ok else 0.0)
    if op in ("eq", "neq"):
        e = norm(field, exp)
        ok = (a == e) if op == "eq" else (a != e)
        return ok, (0.75 if ok else 0.0)
    if not isinstance(a, float) or isinstance(a, bool):
        return _SKIP, 0.0
    if op == "between":
        try:
            lo, hi = (norm(field, x) for x in exp)
        except (TypeError, ValueError):
            return _SKIP, 0.0
        if not isinstance(lo, float) or not isinstance(hi, float):
            return _SKIP, 0.0
        ok = lo <= a <= hi
        margin = min(a - lo, hi - a) / max((hi - lo) / 2, 1.0)
        return ok, (0.5 + 0.5 * min(1.0, max(0.0, margin)) if ok else 0.0)
    e = norm(field, exp)
    if not isinstance(e, float) or isinstance(e, bool):
        return _SKIP, 0.0
    ok = {"gte": a >= e, "gt": a > e, "lte": a <= e, "lt": a < e}.get(op)
    if ok is None:
        return _SKIP, 0.0
    ratio = ((a - e) if op in ("gte", "gt") else (e - a)) / max(abs(e), 1.0)
    return ok, (0.5 + min(0.5, max(0.0, ratio)) if ok else 0.0)


def evaluate_scheme(conditions: list[dict], profile: dict) -> dict:
    """status: 'eligible' | 'ineligible' | 'unknown' (needs more answers)."""
    failed, missing, comforts, optional_hits, reasons = [], [], [], 0, []
    for c in conditions or []:
        res, comfort = evaluate_condition(c, profile)
        mandatory = c.get("mandatory", True)
        if res == _SKIP:
            continue
        if res is None:
            if mandatory and c["field"] not in missing:
                missing.append(c["field"])
            continue
        if res:
            if mandatory:
                comforts.append(comfort)
            else:
                optional_hits += max(1, min(3, int(c.get("weight", 1))))
            if c.get("note") and len(reasons) < 4:
                reasons.append(c["note"])
        elif mandatory:
            failed.append(c.get("note") or c["field"])
    status = "ineligible" if failed else ("unknown" if missing else "eligible")
    return {"status": status, "failed": failed, "missing": missing, "comforts": comforts,
            "optional_hits": optional_hits, "reasons": reasons}


_COMPETITION_PENALTY = {"low": 0, "medium": 5, "high": 12}


def chance_score(scheme, ev: dict, profile: dict) -> tuple[int, list[str]]:
    """Realistic 'chances to get' 5..97 from comfort of fit, preference matches, quota priority and competition."""
    reasons = list(ev["reasons"])
    comfort = sum(ev["comforts"]) / len(ev["comforts"]) if ev["comforts"] else 0.6
    score = 40 + 30 * comfort
    if ev["optional_hits"]:
        score += min(15, 5 * ev["optional_hits"])
        reasons.append("You meet optional preference criteria")
    if profile.get("category") in (scheme.quota_categories or []):
        score += 10
        reasons.append(f"Priority/reserved quota for {profile['category']} applicants")
    if comfort >= 0.9:
        reasons.append("You meet the limits with a comfortable margin")
    score -= _COMPETITION_PENALTY.get(scheme.competition_level or "medium", 5)
    return int(max(5, min(97, round(score)))), reasons[:5]


def _spec_for(field: str, scheme_list, registry: dict) -> dict:
    if field in CORE_FIELDS:
        return CORE_FIELDS[field]
    if field in registry:
        return registry[field]
    return {"label": field.replace("_", " ").capitalize() + "?", "type": "text"}


def collect_questions(schemes, profile: dict, registry: dict) -> list[dict]:
    """Only-missing, de-duplicated questions needed by schemes that are still 'unknown'."""
    need: dict[str, int] = {}
    for s in schemes:
        ev = evaluate_scheme(s.eligibility, profile)
        if ev["status"] == "unknown":
            for f in ev["missing"]:
                need[f] = need.get(f, 0) + 1
    out = []
    for f, n in sorted(need.items(), key=lambda kv: -kv[1]):
        spec = _spec_for(f, schemes, registry)
        out.append({"key": f, "label": spec["label"], "type": spec["type"], "options": spec.get("options") or [],
                    "unit": spec.get("unit"), "used_by_count": n})
    return out


def coerce_answer(spec: dict, value: Any):
    t = spec["type"]
    if t == "number":
        try:
            return float(str(value).replace(",", ""))
        except ValueError:
            raise ValueError("must be a number")
    if t == "boolean":
        v = norm("x", value)
        if not isinstance(v, bool):
            raise ValueError("must be yes/no")
        return v
    if t == "select":
        lookup = {str(o).lower(): o for o in spec.get("options", [])}
        if str(value).strip().lower() not in lookup:
            raise ValueError(f"must be one of {list(lookup.values())}")
        return lookup[str(value).strip().lower()]
    return str(value).strip()[:200]


# ---- combinable (non-overlapping) schemes ----
def _n(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def are_combinable(a, b) -> bool:
    if set(a.benefit_tags or []) & set(b.benefit_tags or []):
        return False  # same kind of benefit would overlap
    if a.exclusivity_group and a.exclusivity_group == b.exclusivity_group:
        return False
    if _n(b.name) in {_n(x) for x in (a.mutually_exclusive_with or [])}:
        return False
    if _n(a.name) in {_n(x) for x in (b.mutually_exclusive_with or [])}:
        return False
    return True


def build_combinations(items: list[tuple], top_n: int = 8, max_sets: int = 3) -> list[list]:
    """items: [(scheme, percent)] sorted desc. Greedy stacks seeded from each top scheme; returns best distinct stacks."""
    seen, stacks = set(), []
    for i in range(min(top_n, len(items))):
        stack = [items[i]]
        for j, cand in enumerate(items):
            if j != i and all(are_combinable(cand[0], m[0]) for m in stack):
                stack.append(cand)
        ids = frozenset(s.id for s, _ in stack)
        if len(stack) >= 2 and ids not in seen:
            seen.add(ids)
            stacks.append(sorted(stack, key=lambda t: -t[1]))
    stacks.sort(key=lambda st: (-len(st), -sum(p for _, p in st)))
    return stacks[:max_sets]
