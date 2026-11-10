"""D5 CP-SAT 排程器测试（使用真实 POI 数据，离线）。"""
from __future__ import annotations

from app.checks.itinerary import run_all
from app.optimizer.cpsat_scheduler import order_day, schedule
from app.tools.poi_search import load_city_pois, select_candidates


def _setup(city: str = "北京", days: int = 2, interests: list[str] | None = None, budget: int | None = 1500):
    pois = load_city_pois(city)
    poi_map = {poi["id"]: poi for poi in pois}
    request = {
        "city": city,
        "days": days,
        "budget_cny": budget,
        "interests": interests if interests is not None else ["历史"],
        "constraints": [],
        "hotel_level": "经济型",
        "travelers": 1,
    }
    candidates = select_candidates(pois, request, limit=15)
    return request, candidates, poi_map


def test_schedule_returns_feasible_itinerary() -> None:
    request, candidates, poi_map = _setup()
    result = schedule(request, candidates, poi_map)
    assert result["status"] in ("ok", "fallback")
    itinerary = result["itinerary"]
    assert itinerary is not None
    checks = {check["check"]: check for check in run_all(itinerary, request, poi_map)}
    assert all(check["ok"] for check in checks.values()), checks
    assert len(itinerary["days"]) == 2
    assert all(2 <= len(day["spots"]) <= 3 for day in itinerary["days"])


def test_schedule_respects_budget_and_no_duplicates() -> None:
    request, candidates, poi_map = _setup(budget=100)
    result = schedule(request, candidates, poi_map)
    itinerary = result["itinerary"]
    if itinerary is None:
        return  # 预算过紧允许无解
    spots = [spot for day in itinerary["days"] for spot in day["spots"]]
    assert len({spot["poi_id"] for spot in spots}) == len(spots)
    total_ticket = sum(float(poi_map[spot["poi_id"]].get("ticket_cny") or 0) for spot in spots)
    assert total_ticket <= 100


def test_schedule_infeasible_without_candidates() -> None:
    request = {"city": "北京", "days": 2, "budget_cny": 1000, "interests": ["历史"], "constraints": []}
    result = schedule(request, [], {})
    assert result["status"] == "infeasible"
    assert result["itinerary"] is None


def test_schedule_is_deterministic() -> None:
    request, candidates, poi_map = _setup(days=3)
    first = schedule(request, candidates, poi_map)
    second = schedule(request, candidates, poi_map)
    assert first["itinerary"] == second["itinerary"]
    assert first["objective"] == second["objective"]


def test_schedule_four_days_city() -> None:
    request, candidates, poi_map = _setup(city="成都", days=4, interests=["历史", "自然"])
    result = schedule(request, candidates, poi_map)
    itinerary = result["itinerary"]
    assert itinerary is not None
    checks = {check["check"]: check for check in run_all(itinerary, request, poi_map)}
    assert all(check["ok"] for check in checks.values()), checks
    assert len(itinerary["days"]) == 4


def test_order_day_returns_time_ordered_spots() -> None:
    pois = load_city_pois("北京")
    poi_map = {poi["id"]: poi for poi in pois}
    ordered = order_day([pois[0]["id"], pois[1]["id"]], poi_map)
    assert ordered is not None
    assert len(ordered["spots"]) == 2
    assert ordered["spots"][0]["start"] <= ordered["spots"][1]["start"]
