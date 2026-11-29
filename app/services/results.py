from .eligibility import build_combinations, chance_score, evaluate_scheme


def tier(p: int) -> tuple[str, str]:
    if p >= 75:
        return "highly_recommended", "green"
    if p >= 50:
        return "recommended", "yellow"
    return "poorly_recommended", "red"


def card(s, percent: int | None = None, reasons: list | None = None, cart_ids: set | None = None) -> dict:
    d = {
        "id": s.id, "name": s.name, "level": s.level, "description": s.description, "benefits": s.benefits,
        "benefit_tags": s.benefit_tags, "official_link": s.official_link, "link_verified": s.link_verified,
        "status": s.status, "opening_date": s.opening_date, "last_date": s.last_date,
        "in_cart": bool(cart_ids and s.id in cart_ids),
    }
    if percent is not None:
        label, color = tier(percent)
        d.update(chance_percent=percent, recommendation=label, badge_color=color, match_reasons=reasons or [])
    return d


def evaluate_all(schemes, profile: dict) -> list[tuple]:
    """-> [(scheme, ev, percent, reasons)] for eligible schemes sorted by chance desc."""
    rows = []
    for s in schemes:
        ev = evaluate_scheme(s.eligibility, profile)
        if ev["status"] == "eligible":
            pct, why = chance_score(s, ev, profile)
            rows.append((s, ev, pct, why))
    rows.sort(key=lambda r: -r[2])
    return rows


def build_results(schemes, profile: dict, cart_ids: set | None = None) -> dict:
    rows, pending, inelig = [], 0, 0
    for s in schemes:
        st = evaluate_scheme(s.eligibility, profile)["status"]
        pending += st == "unknown"
        inelig += st == "ineligible"
    rows = evaluate_all(schemes, profile)
    cards = [card(s, p, why, cart_ids) for s, _, p, why in rows]
    stacks = build_combinations([(s, p) for s, _, p, _ in rows])
    combos = [{
        "scheme_ids": [s.id for s, _ in st],
        "scheme_names": [s.name for s, _ in st],
        "benefit_summary": [f"{s.name}: {s.benefits}" for s, _ in st],
        "average_chance_percent": round(sum(p for _, p in st) / len(st)),
    } for st in stacks]
    return {
        "top_recommended": cards[:3],
        "combinable_schemes": combos,
        "other_eligible": cards[3:],
        "eligible_count": len(cards),
        "pending_more_info_count": pending,
        "not_eligible_count": inelig,
    }
