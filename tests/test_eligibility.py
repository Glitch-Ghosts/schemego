"""Pure-logic tests (no network, no DB). Run: pytest -q"""
from types import SimpleNamespace as NS

from app.services.eligibility import (are_combinable, build_combinations, chance_score, coerce_answer,
                                      collect_questions, evaluate_scheme)

PROFILE = {"age": 21, "annual_income": 250000, "category": "OBC", "gender": "Female", "education": "12th Pass", "state": "Maharashtra"}


def scheme(id_, name, elig, tags=("scholarship",), quota=(), comp="medium", **kw):
    return NS(id=id_, name=name, eligibility=elig, benefit_tags=list(tags), quota_categories=list(quota),
              competition_level=comp, exclusivity_group=kw.get("grp"), mutually_exclusive_with=kw.get("excl", []))


def test_eligible_ineligible_unknown():
    ok = [{"field": "annual_income", "op": "lte", "value": 800000}, {"field": "education", "op": "gte", "value": "12th Pass"}]
    assert evaluate_scheme(ok, PROFILE)["status"] == "eligible"
    assert evaluate_scheme([{"field": "age", "op": "gte", "value": 25}], PROFILE)["status"] == "ineligible"
    assert evaluate_scheme([{"field": "has_gst", "op": "eq", "value": True}], PROFILE)["status"] == "unknown"
    # a definite failure beats a missing answer -> no pointless question is asked
    both = [{"field": "has_gst", "op": "eq", "value": True}, {"field": "age", "op": "gte", "value": 25}]
    assert evaluate_scheme(both, PROFILE)["status"] == "ineligible"


def test_questions_deduplicated_and_only_missing():
    q = {"label": "Do you have GST registration?", "type": "boolean", "options": []}
    c = [{"field": "has_gst", "op": "eq", "value": True}]
    s1, s2 = scheme(1, "A", c), scheme(2, "B", c + [{"field": "age", "op": "gte", "value": 18}])
    qs = collect_questions([s1, s2], PROFILE, {"has_gst": q})
    assert [x["key"] for x in qs] == ["has_gst"] and qs[0]["used_by_count"] == 2
    assert collect_questions([s1], {**PROFILE, "has_gst": True}, {"has_gst": q}) == []


def test_chance_quota_and_competition():
    elig = [{"field": "annual_income", "op": "lte", "value": 800000}]
    plain = scheme(1, "P", elig, comp="high")
    quota = scheme(2, "Q", elig, quota=["OBC"], comp="low")
    ev = evaluate_scheme(elig, PROFILE)
    p1, _ = chance_score(plain, ev, PROFILE)
    p2, why = chance_score(quota, ev, PROFILE)
    assert p2 > p1 and 5 <= p1 <= 97 and any("quota" in w for w in why)


def test_combinable():
    a, b = scheme(1, "Edu Grant", [], tags=["scholarship"]), scheme(2, "Study Loan", [], tags=["loan"])
    c = scheme(3, "Another Scholarship", [], tags=["scholarship"])
    d = scheme(4, "Skill", [], tags=["training"], excl=["Study Loan"])
    assert are_combinable(a, b) and not are_combinable(a, c) and not are_combinable(d, b)
    stacks = build_combinations([(a, 90), (b, 80), (c, 70), (d, 60)])
    assert stacks and {s.id for s, _ in stacks[0]} >= {1, 2}


def test_coerce():
    assert coerce_answer({"type": "boolean"}, "Yes") is True
    assert coerce_answer({"type": "number"}, "1,200") == 1200.0
    assert coerce_answer({"type": "select", "options": ["A", "B"]}, "b") == "B"
