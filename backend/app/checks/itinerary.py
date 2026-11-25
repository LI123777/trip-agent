"""8 类硬断言（核心评测资产）。全部返回 {ok, error_type, detail}。"""
from __future__ import annotations

from app.utils.time_grid import CITY_SPEED_KMH, haversine_km, to_min, travel_minutes

DAY_LIMIT_MIN = 600  # 10 小时


def schema_valid(itinerary: dict) -> dict:
    if not isinstance(itinerary, dict):
        return {"ok": False, "error_type": "schema", "detail": "not an object"}
    if "city" not in itinerary or "days" not in itinerary:
        return {"ok": False, "error_type": "schema", "detail": "missing city/days"}
    for day in itinerary["days"]:
        if "day" not in day or "spots" not in day:
            return {"ok": False, "error_type": "schema", "detail": "missing day/spots"}
        for spot in day["spots"]:
            if not {"poi_id", "name"} <= set(spot):
                return {"ok": False, "error_type": "schema", "detail": "missing poi_id/name"}
    return {"ok": True}


def city_consistency(itinerary: dict, pois: dict) -> dict:
    city = itinerary.get("city")
    for day in itinerary.get("days", []):
        for spot in day.get("spots", []):
            poi = pois.get(spot["poi_id"])
            if poi is not None and poi.get("city") != city:
                return {"ok": False, "error_type": "city_consistency", "detail": spot["poi_id"]}
    return {"ok": True}


def poi_exists(itinerary: dict, pois: dict) -> dict:
    for day in itinerary.get("days", []):
        for spot in day.get("spots", []):
            if spot["poi_id"] not in pois:
                return {"ok": False, "error_type": "poi_not_found", "detail": spot["poi_id"]}
    return {"ok": True}


def day_count_ok(itinerary: dict, request: dict) -> dict:
    expected = request["days"]
    actual = len(itinerary.get("days", []))
    if actual != expected:
        return {"ok": False, "error_type": "day_count", "detail": f"expected {expected}, got {actual}"}
    return {"ok": True}


def no_duplicate(itinerary: dict) -> dict:
    seen = set()
    for day in itinerary.get("days", []):
        for spot in day.get("spots", []):
            if spot["poi_id"] in seen:
                return {"ok": False, "error_type": "duplicate", "detail": spot["poi_id"]}
            seen.add(spot["poi_id"])
    return {"ok": True}


def budget_ok(itinerary: dict, request: dict, pois: dict) -> dict:
    budget = request.get("budget_cny")
    if budget is None:
        return {"ok": True}
    from app.utils.cost_model import estimate_cost

    breakdown = estimate_cost(request, itinerary, pois)
    if not breakdown["within_budget"]:
        return {
            "ok": False,
            "error_type": "budget_exceeded",
            "detail": (
                f"总费用 ¥{breakdown['total']} > 预算 ¥{int(budget)}（门票 {breakdown['tickets']} / "
                f"酒店 {breakdown['hotel']} / 餐饮 {breakdown['meals']} / "
                f"市内交通 {breakdown['local_transport']} / 城际路费 {breakdown['intercity_transport']}）"
            ),
        }
    return {
        "ok": True,
        "detail": (
            f"总费用 ¥{breakdown['total']} ≤ 预算 ¥{int(budget)}（酒店 {breakdown['hotel_level']} × "
            f"{breakdown['hotel_nights']} 晚）"
        ),
    }


def interest_match(itinerary: dict, request: dict, pois: dict) -> dict:
    interests = set(request.get("interests", []))
    if not interests:
        return {"ok": True}
    spots = [spot for day in itinerary.get("days", []) for spot in day.get("spots", [])]
    if not spots:
        return {"ok": False, "error_type": "interest", "detail": "no spots"}
    hit = sum(1 for spot in spots if interests & set(pois.get(spot["poi_id"], {}).get("tags", [])))
    ratio = hit / len(spots)
    if ratio < 0.6:
        return {"ok": False, "error_type": "interest", "detail": f"ratio={ratio:.2f}"}
    return {"ok": True}


def _parse_hhmm(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if ":" not in text:
        return None
    parts = text.split(":")
    if len(parts) != 2 or not (parts[0].isdigit() and parts[1].isdigit()):
        return None
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute


def time_feasible(itinerary: dict, pois: dict, limit_h: float = 10.0) -> dict:
    for day in itinerary.get("days", []):
        clock = 9 * 60
        day_start: int | None = None
        prev = None
        for spot in day.get("spots", []):
            poi = pois.get(spot["poi_id"])
            if poi is None:
                continue
            open_min = to_min(poi.get("open", "09:00"))
            close_min = to_min(poi.get("close", "17:00"))
            duration = int(poi.get("duration_min", 90))
            travel = 0
            if prev is not None:
                dist = haversine_km(prev["lat"], prev["lon"], poi["lat"], poi["lon"])
                travel = travel_minutes(dist)

            raw_start = spot.get("start")
            raw_end = spot.get("end")
            if raw_start or raw_end:
                start_min = _parse_hhmm(raw_start)
                end_min = _parse_hhmm(raw_end)
                if start_min is None or end_min is None or start_min >= end_min:
                    return {
                        "ok": False,
                        "error_type": "invalid_time_slot",
                        "detail": f"{spot['poi_id']} ({raw_start}-{raw_end})",
                    }
                if prev is not None and start_min < clock:
                    return {
                        "ok": False,
                        "error_type": "time_overlap",
                        "detail": f"{spot['poi_id']} ({raw_start} 早于上一点结束)",
                    }
                if prev is not None and start_min < clock + travel:
                    return {
                        "ok": False,
                        "error_type": "insufficient_travel_time",
                        "detail": f"{spot['poi_id']} 需交通约 {travel} 分钟",
                    }
                if start_min < open_min or end_min > close_min:
                    return {
                        "ok": False,
                        "error_type": "outside_open_hours",
                        "detail": f"{spot['poi_id']} ({raw_start}-{raw_end} 超出营业 {poi.get('open', '09:00')}-{poi.get('close', '17:00')})",
                    }
                if day_start is None:
                    day_start = start_min
                clock = end_min
            else:
                if prev is not None:
                    clock += travel
                clock = max(clock, open_min)
                if day_start is None:
                    day_start = 9 * 60
                clock += duration
                if clock > close_min:
                    return {"ok": False, "error_type": "time_overrun", "detail": spot["poi_id"]}
            prev = poi
        if day_start is not None and clock - day_start > limit_h * 60:
            return {"ok": False, "error_type": "day_too_long", "detail": day.get("day")}
    return {"ok": True}


CHECKS = (
    ("schema_valid", lambda it, req, pois: schema_valid(it)),
    ("city_consistency", lambda it, req, pois: city_consistency(it, pois)),
    ("poi_exists", lambda it, req, pois: poi_exists(it, pois)),
    ("day_count_ok", lambda it, req, pois: day_count_ok(it, req)),
    ("no_duplicate", lambda it, req, pois: no_duplicate(it)),
    ("budget_ok", lambda it, req, pois: budget_ok(it, req, pois)),
    ("interest_match", lambda it, req, pois: interest_match(it, req, pois)),
    ("time_feasible", lambda it, req, pois: time_feasible(it, pois)),
)


def run_all(itinerary: dict, request: dict, pois: dict) -> list[dict]:
    results = []
    for name, check in CHECKS:
        try:
            outcome = check(itinerary, request, pois)
        except Exception as exc:  # noqa: BLE001
            outcome = {"ok": False, "error_type": "check_exception", "detail": f"{name}: {exc}"}
        results.append({"check": name, **outcome})
    return results
