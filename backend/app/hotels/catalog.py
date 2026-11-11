# -*- coding: utf-8 -*-
"""城市酒店名录：真实酒店名称（高德 POI）+ 按档次的房价估算。

数据：backend/data/hotels/{adcode}.json（scripts/fetch_hotels.py 抓取）
用途：
- 前端 Home 让用户选具体酒店（自动推荐 / 指定名称）；
- 费用估算：指定了 hotel_name 就用该酒店档次价格，否则用该档推荐酒店；
- 外部携程 API/酒店 MCP 未配置时的「真实名称」数据源（价格仍是估算并标注）。
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

from app.config import DATA_DIR
from app.poi_catalog import city_adcode_map
from app.utils.cost_model import HOTEL_BASE_PER_NIGHT, city_factor, clamp_hotel_level

HOTEL_DIR = DATA_DIR / "hotels"


@lru_cache(maxsize=512)
def load_city_hotels(city: str) -> tuple[dict, ...]:
    adcode = city_adcode_map().get(city)
    if not adcode:
        return ()
    path = HOTEL_DIR / f"{adcode}.json"
    if not path.exists():
        # 全国扩展城市：按需在线抓取酒店（本地 58 城直接读缓存）
        try:
            from app.data.online_fetch import ensure_city_hotels

            ensure_city_hotels(city)
        except Exception:  # noqa: BLE001
            return ()
        if not path.exists():
            return ()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    return tuple(item for item in payload if isinstance(item, dict) and item.get("name"))


def estimate_price(city: str, level: str, rating: float | None = None) -> int:
    base = HOTEL_BASE_PER_NIGHT[clamp_hotel_level(level)] * city_factor(city)
    if rating:
        # 评分越高略上浮（4.0 为基准，最高 +8%）
        base *= 1 + max(-0.05, min((float(rating) - 4.0) * 0.04, 0.08))
    return max(80, round(base))


def list_hotels(
    city: str,
    *,
    level: str | None = None,
    nights: int = 1,
    guests: int = 1,
    limit: int = 5,
    preferred_name: str | None = None,
) -> dict:
    """返回某城某档次的酒店选项（真实名称 + 估算房价），推荐第一个。

    指定 preferred_name 时优先返回该酒店（即使档次不同），方便用户“换酒店”。
    """
    all_hotels = list(load_city_hotels(city))
    target_level = clamp_hotel_level(level)
    nights = max(int(nights), 0)
    guests = max(int(guests), 1)
    rooms = math.ceil(guests / 2)

    from app.utils.cost_model import city_center
    from app.utils.time_grid import haversine_km

    center = city_center(city)

    def enrich(item: dict) -> dict:
        item_level = clamp_hotel_level(item.get("level"))
        price = estimate_price(city, item_level, item.get("rating"))
        distance = None
        if center and item.get("lat") is not None and item.get("lon") is not None:
            distance = round(haversine_km(center[0], center[1], float(item["lat"]), float(item["lon"])), 1)
        return {
            "id": item.get("id"),
            "name": item.get("name"),
            "level": item_level,
            "keytag": item.get("keytag"),
            "rating": item.get("rating"),
            "address": item.get("address") or "",
            "tel": item.get("tel") or "",
            "lat": item.get("lat"),
            "lon": item.get("lon"),
            "distance_km": distance,
            "photo": item.get("photo") or "",
            "price_per_night": price,
            "rooms": rooms,
            "nights": nights,
            "total": price * rooms * nights,
            "source": "amap",
            "source_label": "高德酒店名录（估算价）",
        }

    candidates = [item for item in all_hotels if clamp_hotel_level(item.get("level")) == target_level]
    if not candidates:
        candidates = list(all_hotels)
    candidates.sort(key=lambda item: (-(item.get("rating") or 0), item["name"]))
    options = [enrich(item) for item in candidates[:limit]]

    preferred = None
    if preferred_name:
        normalized = preferred_name.strip()
        for item in all_hotels:
            if item.get("name") == normalized or normalized in str(item.get("name")):
                preferred = enrich(item)
                break
        if preferred is not None:
            if not any(option["name"] == preferred["name"] for option in options):
                options = [preferred] + [option for option in options if option["name"] != preferred["name"]]
            options = options[:limit]
    # 自动推荐优先市中心 12km 内评分最高的酒店，避免把远郊度假村当默认
    near = [option for option in options if option.get("distance_km") is not None and option["distance_km"] <= 12]
    recommended = preferred or (near[0] if near else (options[0] if options else None))
    return {
        "city": city,
        "level": target_level,
        "nights": nights,
        "guests": guests,
        "rooms": rooms,
        "hotels": options,
        "recommended": recommended,
        "source": "amap",
        "source_label": "高德酒店名录（估算价）",
        "note": "酒店名称为高德 POI 真实数据；房价按档次/城市系数估算，配置携程 API 后可换实时价",
    }


def city_hotel_count(city: str) -> int:
    return len(load_city_hotels(city))
