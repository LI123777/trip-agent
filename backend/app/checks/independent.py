"""独立可行性检查器：更严口径（道路系数/人工核对），与主检查器分开报告。"""
from __future__ import annotations

from app.checks import itinerary as base_checks
from app.utils.time_grid import haversine_km, to_min, travel_minutes

STRICT_ROAD_FACTOR = 1.5


def strict_time_feasible(itinerary: dict, pois: dict) -> dict:
    """与主检查器同逻辑，但道路系数更保守（1.5），用于复核。"""
    for day in itinerary.get("days", []):
        clock = 9 * 60
        prev = None
        for spot in day.get("spots", []):
            poi = pois.get(spot["poi_id"])
            if poi is None:
                continue
            if prev is not None:
                dist = haversine_km(prev["lat"], prev["lon"], poi["lat"], poi["lon"])
                clock += travel_minutes(dist * STRICT_ROAD_FACTOR / 1.35)
            clock = max(clock, to_min(poi.get("open", "09:00")))
            clock += int(poi.get("duration_min", 90))
            if clock > to_min(poi.get("close", "17:00")):
                return {"ok": False, "error_type": "time_overrun_strict", "detail": spot["poi_id"]}
            prev = poi
    return {"ok": True}


def run_all(itinerary: dict, request: dict, pois: dict) -> list[dict]:
    base = base_checks.run_all(itinerary, request, pois)
    base.append({"check": "time_feasible_strict", **strict_time_feasible(itinerary, pois)})
    return base
