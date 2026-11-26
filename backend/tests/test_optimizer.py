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


def test_schedule_with_must_visit_exclude_and_earliest_start() -> None:
    request, candidates, poi_map = _setup(city="北京", days=2, interests=["历史"], budget=2500)
    non_food = [poi for poi in candidates if poi.get("category") != "food"]
    must_id = non_food[0]["id"]
    exclude_id = non_food[1]["id"]
    result = schedule(
        request,
        candidates,
        poi_map,
        solver_options={
            "must_visit_ids": [must_id],
            "exclude_ids": [exclude_id],
            "earliest_start": "10:00",
            "max_per_day": 2,
            "min_non_food_per_day": 2,
        },
    )
    assert result["status"] == "ok", result
    itinerary = result["itinerary"]
    assert itinerary is not None
    all_spots = [spot for day in itinerary["days"] for spot in day["spots"]]
    all_ids = {spot["poi_id"] for spot in all_spots}
    assert must_id in all_ids
    assert exclude_id not in all_ids
    assert all(spot["start"] >= "10:00" for spot in all_spots)
    checks = run_all(itinerary, request, poi_map)
    assert all(item["ok"] for item in checks), checks


def test_schedule_with_locked_days_preserves_locked_and_avoids_duplicates() -> None:
    request, candidates, poi_map = _setup(city="北京", days=2, interests=["历史"], budget=2500)
    initial = schedule(request, candidates, poi_map)
    assert initial["itinerary"] is not None
    locked_day2 = initial["itinerary"]["days"][1]["spots"]
    locked_ids = {spot["poi_id"] for spot in locked_day2}

    revised = schedule(
        request,
        candidates,
        poi_map,
        solver_options={
            "locked_days": {2: locked_day2},
            "earliest_start": "10:00",
            "min_non_food_per_day": 2,
        },
    )
    assert revised["status"] == "ok", revised
    itinerary = revised["itinerary"]
    assert itinerary is not None
    assert [s["poi_id"] for s in itinerary["days"][1]["spots"]] == [s["poi_id"] for s in locked_day2]
    day1_ids = {s["poi_id"] for s in itinerary["days"][0]["spots"]}
    assert not (day1_ids & locked_ids)
    assert all(item["ok"] for item in run_all(itinerary, request, poi_map))


def test_schedule_returns_structured_infeasibility_diagnosis() -> None:
    request, candidates, poi_map = _setup(city="北京", days=2, interests=["历史"], budget=2500)
    missing = schedule(request, candidates, poi_map, solver_options={"must_visit_ids": ["nonexistent_poi"]})
    assert missing["status"] == "infeasible"
    assert missing["diagnosis"]["reason_code"] == "must_visit_not_found"
    assert missing["diagnosis"]["relaxation_hints"]

    late = schedule(
        request,
        candidates,
        poi_map,
        solver_options={"must_visit_ids": [candidates[0]["id"]], "earliest_start": "16:30"},
    )
    assert late["status"] == "infeasible"
    assert late["diagnosis"]["reason_code"] in ("time_window_conflict", "constraints_overconstrained")
    assert late["diagnosis"]["relaxation_hints"]


def test_order_day_shifts_start_for_daytime_and_night_mix() -> None:
    from app.checks.itinerary import time_feasible
    from app.optimizer.cpsat_scheduler import order_day

    pois = {
        "museum": {
            "id": "museum",
            "name": "市博物馆",
            "category": "museum",
            "lat": 39.90,
            "lon": 116.40,
            "open": "09:00",
            "close": "17:00",
            "duration_min": 120,
        },
        "night": {
            "id": "night",
            "name": "夜景地标",
            "category": "night",
            "lat": 39.91,
            "lon": 116.41,
            "open": "18:00",
            "close": "22:00",
            "duration_min": 120,
        },
    }
    ordered = order_day(["museum", "night"], pois, start_min=9 * 60)
    assert ordered is not None
    # 首点自动顺延至 >= 10:00，使总日跨度 <= 10 小时
    assert ordered["spots"][0]["start"] >= "10:00"
    assert ordered["spots"][1]["end"] == "20:00"
    check = time_feasible({"days": [{"day": 1, "spots": ordered["spots"]}]}, pois)
    assert check["ok"], check


def test_schedule_food_only_relaxes_non_food_and_keeps_interest_match() -> None:
    request, candidates, poi_map = _setup(city="北京", days=3, interests=["美食"], budget=2000)
    # 即便外部传入了冲突的 min_non_food_per_day=2，求解器也应优先保住硬约束 interest_match >= 60%
    result = schedule(
        request,
        candidates,
        poi_map,
        solver_options={"earliest_start": "10:00", "max_per_day": 3, "min_non_food_per_day": 2},
    )
    assert result["status"] == "ok", result
    checks = run_all(result["itinerary"], request, poi_map)
    assert all(item["ok"] for item in checks), checks


def test_schedule_diagnoses_exclude_conflicts_with_interest() -> None:
    request, candidates, poi_map = _setup(city="北京", days=2, interests=["夜景"], budget=2500)
    result = schedule(
        request,
        candidates,
        poi_map,
        solver_options={"exclude_categories": ["night", "attraction", "park", "museum", "art", "food"]},
    )
    assert result["status"] == "infeasible"
    assert result["diagnosis"]["reason_code"] == "exclude_conflicts_with_interest"
    assert result["diagnosis"]["relaxation_hints"]
