# -*- coding: utf-8 -*-
"""费用估算：门票 + 酒店 + 餐饮 + 市内交通 + 城际路费。

设计原则：
- 在实时模式（COST_REALTIME=1）下优先接入 MCP 真实数据（12306/高德铁路车次与票价、高德市内公交/地铁线路与票价、
  携程/OTA/高德酒店、外部门票 MCP），不可用或离线模式（COST_REALTIME=0）自动降级为可解释的本地估算；
- 酒店档次由用户选择（经济型 / 舒适型 / 豪华型），按间夜计价；
- 路费 = 城际往返（铁路真实票价或距离估算）+ 市内交通（实测公交/地铁票价或按天数×人数估算）；
- 预算硬断言用 total ≤ budget，CP-SAT 只用 fixed cost（不含门票）约束选点。
"""
from __future__ import annotations

import math
from functools import lru_cache

from app.utils.time_grid import haversine_km

HOTEL_LEVELS = ("经济型", "舒适型", "豪华型")
DEFAULT_HOTEL_LEVEL = "舒适型"

# 每间夜基准价（元），按城市系数调整
HOTEL_BASE_PER_NIGHT = {"经济型": 220, "舒适型": 450, "豪华型": 900}
MEAL_PER_DAY = {"经济型": 80, "舒适型": 120, "豪华型": 200}
LOCAL_TRANSPORT_PER_DAY = {"经济型": 25, "舒适型": 40, "豪华型": 70}
HOTEL_COMMUTE_BASELINE_PER_DAY = 6.0  # 有实测段间公交/地铁票价时，补充酒店往返首尾景点的单人日均基线
MAX_LIVE_TRANSIT_LEGS = 6

MUNICIPALITIES = {"北京", "上海", "天津", "重庆"}
PROVINCIAL_CAPITALS = {
    "石家庄", "太原", "呼和浩特", "沈阳", "长春", "哈尔滨", "南京", "杭州", "合肥", "福州",
    "南昌", "济南", "郑州", "武汉", "长沙", "广州", "南宁", "海口", "成都", "贵阳", "昆明",
    "拉萨", "西安", "兰州", "西宁", "银川", "乌鲁木齐",
}
HOT_TOURIST_CITIES = {"三亚", "大理", "丽江", "桂林", "黄山", "张家界", "厦门", "青岛", "敦煌", "喀什", "日喀则"}
DEFAULT_TRAVELERS = 1


def clamp_hotel_level(value: str | None) -> str:
    """将酒店档次规范化为合法枚举（经济型 / 舒适型 / 豪华型），非法值回退舒适型。"""
    return value if value in HOTEL_LEVELS else DEFAULT_HOTEL_LEVEL


def city_factor(city: str | None) -> float:
    """物价系数：直辖市 1.3、省会 1.1、热门旅游城市 1.2、其他 0.95。"""
    if not city:
        return 1.0
    if city in MUNICIPALITIES:
        return 1.3
    if city in HOT_TOURIST_CITIES:
        return 1.2
    if city in PROVINCIAL_CAPITALS:
        return 1.1
    return 0.95


@lru_cache(maxsize=512)
def city_center(city: str) -> tuple[float, float] | None:
    """城市中心坐标：优先城市目录（高德行政区划中心点），回退本地 POI 中位坐标。"""
    try:
        from app.poi_catalog import city_coord_map

        coords = city_coord_map().get(city)
        if coords:
            return coords
    except Exception:  # noqa: BLE001
        pass
    try:
        from app.tools.poi_search import load_city_pois

        pois = load_city_pois(city)
    except Exception:  # noqa: BLE001
        return None
    if not pois:
        return None
    lats = sorted(float(poi["lat"]) for poi in pois if poi.get("lat") is not None)
    lons = sorted(float(poi["lon"]) for poi in pois if poi.get("lon") is not None)
    if not lats or not lons:
        return None
    return lats[len(lats) // 2], lons[len(lons) // 2]


def intercity_estimate(request: dict) -> dict:
    """城际往返路费：优先 12306/高德铁路 MCP，失败降级高德路径或距离估算（带 source 标注）。"""
    from app.integrations.providers import get_travel_cost

    result = get_travel_cost(request)
    reference = result.get("reference") or {}
    trains = result.get("trains") or reference.get("trains") or []
    recommended_train = result.get("recommended_train") or reference.get("recommended_train") or (trains[0] if trains else None)
    return {
        "cost": int(result.get("cost") or 0),
        "one_way_cny": result.get("one_way_cny") or reference.get("one_way_cny"),
        "mode": result.get("mode") or "未计算",
        "one_way_km": result.get("one_way_km"),
        "origin": str(request.get("origin_city") or "") or None,
        "recommended_train": recommended_train,
        "trains": trains,
        "note": result.get("note", ""),
        "source": result.get("source", "estimate"),
        "source_label": result.get("source_label", "本地估算"),
        "reference": reference,
    }


def _resolve_spot_geo(spot: dict, poi_map: dict | None) -> dict | None:
    """从点位自身或城市 POI 映射中解析名称与经纬度，用于计算段间市内公交/地铁换乘。"""
    poi = (poi_map or {}).get(spot.get("poi_id"), {}) if poi_map is not None else {}
    lat = spot.get("lat") if spot.get("lat") is not None else poi.get("lat")
    lon = spot.get("lon") if spot.get("lon") is not None else poi.get("lon")
    if lat is None or lon is None:
        return None
    return {
        "name": str(spot.get("name") or poi.get("name") or "景点"),
        "lat": float(lat),
        "lon": float(lon),
    }


def _collect_local_transit_legs(city: str, itinerary: dict | None, poi_map: dict | None) -> list[dict]:
    """按天串联相邻景点并调用实时公交/地铁查询；跳过 <250m 步行段且受 MAX_LIVE_TRANSIT_LEGS 上限控耗时。"""
    if not city or not itinerary:
        return []
    from app.integrations.providers import get_local_transit

    legs: list[dict] = []
    for day_obj in itinerary.get("days") or []:
        day_num = int(day_obj.get("day") or 1)
        geos = [geo for spot in (day_obj.get("spots") or []) if (geo := _resolve_spot_geo(spot, poi_map)) is not None]
        for prev_geo, curr_geo in zip(geos, geos[1:]):
            if len(legs) >= MAX_LIVE_TRANSIT_LEGS:
                return legs
            if haversine_km(prev_geo["lat"], prev_geo["lon"], curr_geo["lat"], curr_geo["lon"]) < 0.25:
                continue
            leg = get_local_transit(city, prev_geo, curr_geo)
            if not leg:
                continue
            legs.append(
                {
                    "day": day_num,
                    "from_name": prev_geo["name"],
                    "to_name": curr_geo["name"],
                    "mode": str(leg.get("mode") or "公交/地铁"),
                    "lines": list(leg.get("lines") or []),
                    "duration_min": int(leg.get("duration_min") or 0),
                    "walking_m": int(leg.get("walking_m") or 0),
                    "distance_km": leg.get("distance_km"),
                    "fare_cny": float(leg.get("fare_cny") or 0),
                    "taxi_fee_cny": leg.get("taxi_fee_cny"),
                    "summary": str(leg.get("summary") or ""),
                    "source": str(leg.get("source") or "mcp:amap_transit"),
                    "source_label": str(leg.get("source_label") or "MCP 高德实时公交/地铁"),
                }
            )
    return legs


def estimate_cost(request: dict, itinerary: dict | None = None, poi_map: dict | None = None) -> dict:
    """完整费用估算。返回 breakdown（含 total / budget / within_budget / 实时车次与公交地铁 / 数据来源）。"""
    from app.integrations.providers import get_hotel_price, get_spot_tickets

    city = str(request.get("city") or "").strip()
    level = clamp_hotel_level(request.get("hotel_level"))
    days = max(int(request.get("days") or 1), 1)
    travelers = max(int(request.get("travelers") or DEFAULT_TRAVELERS), 1)
    factor = city_factor(city)

    hotel_info = get_hotel_price(request)
    nights = int(hotel_info.get("nights", max(days - 1, 0)))
    rooms = int(hotel_info.get("rooms", math.ceil(travelers / 2)))
    hotel = int(hotel_info.get("total", 0))
    meals = round(days * travelers * MEAL_PER_DAY[level])
    intercity = intercity_estimate(request)

    # 市内交通：优先使用 MCP 实测公交/地铁票价与换乘方案，离线/缺失降级分档估算
    local_transit_legs = _collect_local_transit_legs(city, itinerary, poi_map)
    live_legs = [leg for leg in local_transit_legs if leg.get("source") == "mcp:amap_transit"]
    if live_legs:
        legs_by_day: dict[int, list[dict]] = {}
        for leg in live_legs:
            legs_by_day.setdefault(int(leg["day"]), []).append(leg)
        per_person_total = 0.0
        for d in range(1, days + 1):
            day_legs = legs_by_day.get(d)
            if day_legs:
                per_person_total += sum(float(l["fare_cny"]) for l in day_legs) + HOTEL_COMMUTE_BASELINE_PER_DAY
            else:
                per_person_total += LOCAL_TRANSPORT_PER_DAY[level]
        local_transport = round(per_person_total * travelers)
        local_transport_source = "mcp:amap_transit"
        local_transport_source_label = "MCP 高德实时公交/地铁"
        measured_fare = round(sum(float(l["fare_cny"]) for l in live_legs), 1)
        local_transport_note = (
            f"MCP 实测 {len(live_legs)} 段公交/地铁（段间单人 ¥{measured_fare} + 酒店往返基线 ¥{int(HOTEL_COMMUTE_BASELINE_PER_DAY)}/天）× {travelers} 人"
        )
    else:
        local_transport = round(days * travelers * LOCAL_TRANSPORT_PER_DAY[level])
        local_transport_source = "estimate"
        local_transport_source_label = "本地估算"
        local_transport_note = f"¥{LOCAL_TRANSPORT_PER_DAY[level]}/人/天 × {travelers} 人 × {days} 天"

    # 景点门票：严格跳过美食点（food / 美食）；优先外部门票 MCP / 高德有效景区票价 / 权威门票库 / 联网缓存，最后回退 POI 门票并按同行人数折算总价
    from app.utils.ticket_pricing import lookup_catalog_ticket, lookup_web_cached_ticket

    scenic_names: list[str] = []
    if itinerary:
        for day in itinerary.get("days") or []:
            for spot in day.get("spots") or []:
                poi = (poi_map or {}).get(spot.get("poi_id"), {}) if poi_map is not None else {}
                category = str(spot.get("category") or poi.get("category") or "").strip().lower()
                name = str(spot.get("name") or poi.get("name") or "").strip()
                if name and category not in ("food", "美食") and name not in scenic_names:
                    scenic_names.append(name)

    ticket_resp = get_spot_tickets(city, scenic_names) if (itinerary and scenic_names) else None
    verified_tickets: dict[str, float] = (ticket_resp or {}).get("verified_prices") or {}

    tickets_per_person_raw = 0.0
    spot_tickets: dict[str, float] = {}
    if itinerary:
        for day in itinerary.get("days") or []:
            for spot in day.get("spots") or []:
                pid = str(spot.get("poi_id") or "")
                poi = (poi_map or {}).get(pid, {}) if poi_map is not None else {}
                category = str(spot.get("category") or poi.get("category") or "").strip().lower()
                name = str(spot.get("name") or poi.get("name") or "").strip()
                if category in ("food", "美食"):
                    if pid:
                        spot_tickets[pid] = 0.0
                    if name:
                        spot_tickets[name] = 0.0
                    continue

                if name in verified_tickets:
                    unit_ticket = float(verified_tickets[name])
                else:
                    # 即使历史行程或离线单测未走 MCP，若命中权威门票表/14 天联网缓存也优先修正假票价
                    cat_hit = lookup_catalog_ticket(city, name) if (city and name) else None
                    web_hit = lookup_web_cached_ticket(city, name) if (cat_hit is None and city and name) else None
                    if cat_hit is not None:
                        unit_ticket = float(cat_hit[0])
                    elif web_hit is not None:
                        unit_ticket = float(web_hit[0])
                    elif poi_map is not None:
                        unit_ticket = float(poi.get("ticket_cny") or 0)
                    else:
                        unit_ticket = float(spot.get("ticket_cny") or 0)

                unit_ticket = round(max(unit_ticket, 0.0), 1)
                tickets_per_person_raw += unit_ticket
                if pid:
                    spot_tickets[pid] = unit_ticket
                if name:
                    spot_tickets[name] = unit_ticket

    tickets_per_person = round(tickets_per_person_raw)
    tickets = round(tickets_per_person_raw * travelers)
    ticket_source = (ticket_resp or {}).get("source", "poi_catalog") if verified_tickets else "poi_catalog"
    ticket_source_label = (ticket_resp or {}).get("source_label", "权威景区门票库") if verified_tickets else "权威景区门票库"
    ticket_note = (
        str((ticket_resp or {}).get("note") or "")
        if verified_tickets
        else f"单人门票约 ¥{tickets_per_person} × {travelers} 人"
    )

    total = tickets + hotel + meals + local_transport + intercity["cost"]
    budget = request.get("budget_cny")
    return {
        "tickets": tickets,
        "tickets_per_person": tickets_per_person,
        "spot_tickets": spot_tickets,
        "ticket_source": ticket_source,
        "ticket_source_label": ticket_source_label,
        "ticket_note": ticket_note,
        "hotel": hotel,
        "hotel_level": level,
        "hotel_nights": nights,
        "hotel_rooms": rooms,
        "hotel_price_per_night": hotel_info.get("price_per_night"),
        "hotel_name": hotel_info.get("hotel_name"),
        "hotel_rating": hotel_info.get("hotel_rating"),
        "hotel_address": hotel_info.get("hotel_address") or "",
        "hotel_tel": hotel_info.get("hotel_tel") or "",
        "hotel_photo": hotel_info.get("hotel_photo") or "",
        "hotel_distance_km": hotel_info.get("hotel_distance_km"),
        "hotel_source": hotel_info.get("source", "estimate"),
        "hotel_source_label": hotel_info.get("source_label", "本地估算"),
        "hotel_options": (hotel_info.get("hotels") or [])[:3],
        "hotel_note": hotel_info.get("note", ""),
        "city_factor": factor,
        "meals": meals,
        "local_transport": local_transport,
        "local_transport_source": local_transport_source,
        "local_transport_source_label": local_transport_source_label,
        "local_transit_legs": local_transit_legs,
        "intercity_transport": intercity["cost"],
        "intercity_one_way_cny": intercity.get("one_way_cny"),
        "intercity_mode": intercity["mode"],
        "intercity_origin": intercity.get("origin"),
        "intercity_distance_km": intercity.get("one_way_km"),
        "intercity_recommended_train": intercity.get("recommended_train"),
        "intercity_trains": (intercity.get("trains") or [])[:4],
        "intercity_note": intercity.get("note", ""),
        "intercity_source": intercity.get("source", "estimate"),
        "intercity_source_label": intercity.get("source_label", "本地估算"),
        "intercity_reference": intercity.get("reference") or {},
        "travelers": travelers,
        "total": total,
        "budget_cny": budget,
        "within_budget": (total <= int(budget)) if budget is not None else True,
        "assumptions": {
            "tickets": ticket_note,
            "hotel": hotel_info.get("note", ""),
            "meals": f"{level} ¥{MEAL_PER_DAY[level]}/人/天 × {travelers} 人 × {days} 天",
            "local_transport": local_transport_note,
            "intercity": intercity.get("note", "未计城际路费"),
        },
    }


def fixed_cost(request: dict) -> int:
    """不含门票的固定费用（酒店+餐饮+市内交通+城际路费），供 CP-SAT 预算约束用。"""
    return int(estimate_cost(request, itinerary=None)["total"])
