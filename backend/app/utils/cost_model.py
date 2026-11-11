# -*- coding: utf-8 -*-
"""费用估算：门票 + 酒店 + 餐饮 + 市内交通 + 城际路费。

设计原则：
- 只做"可解释的估算"，不是实时报价；所有假设集中在常量里，便于在文档/前端展示；
- 酒店档次由用户选择（经济型 / 舒适型 / 豪华型），按间夜计价；
- 路费 = 城际往返（有出发地时按距离估算）+ 市内交通（按天数×人数）；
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

MUNICIPALITIES = {"北京", "上海", "天津", "重庆"}
PROVINCIAL_CAPITALS = {
    "石家庄", "太原", "呼和浩特", "沈阳", "长春", "哈尔滨", "南京", "杭州", "合肥", "福州",
    "南昌", "济南", "郑州", "武汉", "长沙", "广州", "南宁", "海口", "成都", "贵阳", "昆明",
    "拉萨", "西安", "兰州", "西宁", "银川", "乌鲁木齐",
}
HOT_TOURIST_CITIES = {"三亚", "大理", "丽江", "桂林", "黄山", "张家界", "厦门", "青岛", "敦煌", "喀什", "日喀则"}

# 城际交通估算：距离分档 × 单价，含往返
INTERCITY_TIERS = (
    (700.0, "高铁", 0.45, 60.0),      # <=700km：高铁，最低 60 元/人/单程
    (1600.0, "高铁/飞机", 0.50, 250.0),  # 700–1600km
    (99999.0, "飞机", 0.55, 450.0),   # >1600km：飞机，最低 450 元/人/单程
)
DEFAULT_TRAVELERS = 1


def clamp_hotel_level(value: str | None) -> str:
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
    """城际往返路费：优先外部 MCP/高德实时路径，失败降级估算（带 source 标注）。"""
    from app.integrations.providers import get_travel_cost

    result = get_travel_cost(request)
    return {
        "cost": int(result.get("cost") or 0),
        "mode": result.get("mode") or "未计算",
        "one_way_km": result.get("one_way_km"),
        "origin": str(request.get("origin_city") or "") or None,
        "note": result.get("note", ""),
        "source": result.get("source", "estimate"),
        "source_label": result.get("source_label", "本地估算"),
        "reference": result.get("reference") or {},
    }


def estimate_cost(request: dict, itinerary: dict | None = None, poi_map: dict | None = None) -> dict:
    """完整费用估算。返回 breakdown（含 total / budget / within_budget / 数据来源）。"""
    from app.integrations.providers import get_hotel_price

    level = clamp_hotel_level(request.get("hotel_level"))
    days = max(int(request.get("days") or 1), 1)
    travelers = max(int(request.get("travelers") or DEFAULT_TRAVELERS), 1)
    factor = city_factor(request.get("city"))

    hotel_info = get_hotel_price(request)
    nights = int(hotel_info.get("nights", max(days - 1, 0)))
    rooms = int(hotel_info.get("rooms", math.ceil(travelers / 2)))
    hotel = int(hotel_info.get("total", 0))
    meals = round(days * travelers * MEAL_PER_DAY[level])
    local_transport = round(days * travelers * LOCAL_TRANSPORT_PER_DAY[level])
    intercity = intercity_estimate(request)

    tickets = 0.0
    if itinerary:
        for day in itinerary.get("days") or []:
            for spot in day.get("spots") or []:
                if poi_map is not None:
                    tickets += float((poi_map.get(spot.get("poi_id"), {}) or {}).get("ticket_cny") or 0)
                else:
                    tickets += float(spot.get("ticket_cny") or 0)
    tickets = round(tickets)
    total = tickets + hotel + meals + local_transport + intercity["cost"]
    budget = request.get("budget_cny")
    return {
        "tickets": tickets,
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
        "intercity_transport": intercity["cost"],
        "intercity_mode": intercity["mode"],
        "intercity_origin": intercity.get("origin"),
        "intercity_distance_km": intercity.get("one_way_km"),
        "intercity_note": intercity.get("note", ""),
        "intercity_source": intercity.get("source", "estimate"),
        "intercity_source_label": intercity.get("source_label", "本地估算"),
        "intercity_reference": intercity.get("reference") or {},
        "travelers": travelers,
        "total": total,
        "budget_cny": budget,
        "within_budget": (total <= int(budget)) if budget is not None else True,
        "assumptions": {
            "hotel": hotel_info.get("note", ""),
            "meals": f"{level} ¥{MEAL_PER_DAY[level]}/人/天 × {travelers} 人 × {days} 天",
            "local_transport": f"¥{LOCAL_TRANSPORT_PER_DAY[level]}/人/天 × {travelers} 人 × {days} 天",
            "intercity": intercity.get("note", "未计城际路费"),
        },
    }


def fixed_cost(request: dict) -> int:
    """不含门票的固定费用（酒店+餐饮+市内交通+城际路费），供 CP-SAT 预算约束用。"""
    return int(estimate_cost(request, itinerary=None)["total"])
