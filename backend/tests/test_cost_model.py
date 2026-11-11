"""费用模型测试：酒店档次、住宿晚数、城际路费、预算断言与求解器固定成本约束。"""
from __future__ import annotations

from app.checks.itinerary import budget_ok
from app.optimizer.cpsat_scheduler import schedule
from app.tools.poi_search import load_city_pois, select_candidates
from app.utils.cost_model import city_factor, estimate_cost, fixed_cost, intercity_estimate


def test_hotel_levels_and_nights() -> None:
    base = {"city": "北京", "days": 3, "budget_cny": 5000, "travelers": 1, "origin_city": None}
    economy = estimate_cost({**base, "hotel_level": "经济型"})
    luxury = estimate_cost({**base, "hotel_level": "豪华型"})
    assert economy["hotel_nights"] == 2
    assert luxury["hotel"] > economy["hotel"]
    assert economy["hotel"] > 0
    assert economy["hotel_level"] == "经济型"
    assert economy["total"] == economy["tickets"] + economy["hotel"] + economy["meals"] + economy["local_transport"] + economy["intercity_transport"]


def test_hotel_catalog_gives_real_name() -> None:
    breakdown = estimate_cost({"city": "北京", "days": 2, "budget_cny": 3000, "travelers": 2, "hotel_level": "舒适型"})
    assert breakdown["hotel_source"] == "amap_hotels"
    assert breakdown["hotel_name"]
    assert isinstance(breakdown["hotel_address"], str)
    assert len(breakdown["hotel_options"]) >= 1


def test_one_day_trip_has_no_hotel() -> None:
    breakdown = estimate_cost({"city": "北京", "days": 1, "budget_cny": 1000, "travelers": 1})
    assert breakdown["hotel_nights"] == 0
    assert breakdown["hotel"] == 0


def test_travelers_affect_meals_and_rooms() -> None:
    one = estimate_cost({"city": "成都", "days": 2, "budget_cny": 3000, "travelers": 1})
    three = estimate_cost({"city": "成都", "days": 2, "budget_cny": 3000, "travelers": 3})
    assert three["hotel_rooms"] == 2
    assert three["meals"] > one["meals"]


def test_intercity_estimate() -> None:
    no_origin = intercity_estimate({"city": "北京", "origin_city": None})
    assert no_origin["cost"] == 0
    same_city = intercity_estimate({"city": "北京", "origin_city": "北京"})
    assert same_city["cost"] == 0
    long_trip = intercity_estimate({"city": "北京", "origin_city": "上海", "travelers": 2})
    assert long_trip["cost"] > 0
    assert long_trip["mode"] in ("高铁", "高铁/飞机", "飞机")


def test_fixed_cost_excludes_tickets() -> None:
    request = {"city": "北京", "days": 3, "budget_cny": 3000, "hotel_level": "舒适型", "travelers": 1}
    assert fixed_cost(request) == estimate_cost(request)["total"]


def test_budget_check_uses_total_cost() -> None:
    pois = load_city_pois("北京")
    poi_map = {poi["id"]: poi for poi in pois}
    itinerary = {
        "city": "北京",
        "days": [{"day": 1, "spots": [{"poi_id": pois[0]["id"], "name": pois[0]["name"]}]}],
    }
    low_budget = {"city": "北京", "days": 2, "budget_cny": 300, "hotel_level": "舒适型", "travelers": 1}
    high_budget = {"city": "北京", "days": 2, "budget_cny": 4000, "hotel_level": "经济型", "travelers": 1}
    assert budget_ok(itinerary, low_budget, poi_map)["ok"] is False
    assert budget_ok(itinerary, high_budget, poi_map)["ok"] is True


def test_schedule_infeasible_when_fixed_cost_exceeds_budget() -> None:
    pois = load_city_pois("北京")
    poi_map = {poi["id"]: poi for poi in pois}
    request = {"city": "北京", "days": 2, "budget_cny": 300, "hotel_level": "豪华型", "travelers": 2,
               "interests": ["历史"], "constraints": []}
    result = schedule(request, select_candidates(pois, request, limit=15), poi_map)
    assert result["status"] == "infeasible"
    assert result["itinerary"] is None


def test_schedule_succeeds_with_realistic_budget() -> None:
    pois = load_city_pois("北京")
    poi_map = {poi["id"]: poi for poi in pois}
    request = {"city": "北京", "days": 2, "budget_cny": 2500, "hotel_level": "舒适型", "travelers": 1,
               "interests": ["历史"], "constraints": []}
    result = schedule(request, select_candidates(pois, request, limit=15), poi_map)
    assert result["status"] in ("ok", "fallback")
    assert result["itinerary"] is not None
