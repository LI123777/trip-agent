# -*- coding: utf-8 -*-
"""本地数据缺失城市的按需在线抓取（高德 POI / 酒店），带磁盘缓存与并发锁。

设计：
- 本地 58 城已有 POI/酒店/矩阵，直接读文件，零额外请求；
- 全国其余城市（cities.json 中 local=false）首次被选中时，按需调用高德：
  POI 6 次请求、酒店 3 次请求，写入 data/poi/{adcode}.json / data/hotels/{adcode}.json；
- 失败（无 key/超配额/网络）返回空，由上层给用户友好错误；不阻塞其他城市；
- 测试/离线：设 ONLINE_CITY_DATA=0 关闭在线抓取。
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from app.config import DATA_DIR, settings
from app.utils.ticket_pricing import resolve_ticket_price
from app.utils.time_grid import haversine_km

try:
    from app.poi_catalog import city_adcode_map, load_city_catalog
except Exception:  # noqa: BLE001
    city_adcode_map = lambda: {}  # type: ignore[assignment]
    load_city_catalog = lambda: ()  # type: ignore[assignment]

AMAP_TEXT_URL = "https://restapi.amap.com/v5/place/text"
PAGE_SIZE = 25
REQUEST_SLEEP = 0.2
MAX_BOX_KM = 60.0

POI_QUERIES = {
    "景点": "attraction",
    "博物馆": "museum",
    "公园": "park",
    "美食": "food",
    "美术馆": "art",
    "夜景": "night",
}
POI_QUOTA = {"attraction": 12, "museum": 6, "park": 8, "food": 8, "art": 4, "night": 4}
DURATION_BY_CATEGORY = {"attraction": 120, "museum": 150, "park": 90, "food": 60, "art": 90, "night": 90}
TICKET_BY_CATEGORY = {"attraction": 50, "museum": 60, "park": 0, "food": 0, "art": 40, "night": 30}
TAGS_BY_CATEGORY = {
    "attraction": ["历史", "自然"],
    "museum": ["历史", "艺术"],
    "park": ["自然"],
    "food": ["美食"],
    "art": ["艺术"],
    "night": ["夜景"],
}
DEFAULT_OPEN = ("09:00", "17:00")

HOTEL_QUERIES = {"经济型": "经济型酒店", "舒适型": "舒适型酒店", "豪华型": "豪华酒店"}
HOTEL_LEVEL_CAPS = {"经济型": 8, "舒适型": 8, "豪华型": 8}

_POI_LOCKS: dict[str, threading.Lock] = {}
_HOTEL_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def online_enabled() -> bool:
    return os.getenv("ONLINE_CITY_DATA", "1").lower() not in ("0", "false", "no", "off")


def _lock_for(city: str, hotel: bool = False) -> threading.Lock:
    with _LOCKS_GUARD:
        target = _HOTEL_LOCKS if hotel else _POI_LOCKS
        if city not in target:
            target[city] = threading.Lock()
        return target[city]


def _adcode(city: str) -> str | None:
    return city_adcode_map().get(city)


def _api_get(params: dict) -> dict | None:
    if not settings.amap_api_key:
        return None
    import requests

    try:
        response = requests.get(AMAP_TEXT_URL, params={"key": settings.amap_api_key, **params}, timeout=10)
        body = response.json()
    except Exception:  # noqa: BLE001
        return None
    if body.get("status") != "1":
        return None
    return body


def _parse_location(location: str) -> tuple[float, float] | None:
    try:
        lon_text, lat_text = location.split(",")
        return float(lon_text), float(lat_text)
    except (ValueError, AttributeError):
        return None


def _open_hours(business: dict) -> tuple[str, str, str]:
    raw = " ".join(str(business.get(key) or "") for key in ("opentime_today", "opentime_week"))
    if not raw.strip():
        return DEFAULT_OPEN[0], DEFAULT_OPEN[1], "assumed"
    if "24小时" in raw or "00:00-24:00" in raw:
        return "00:00", "23:59", "amap"
    match = re.search(r"(\d{1,2}):(\d{2})\s*[-–~至]\s*(\d{1,2}):(\d{2})", raw)
    if not match:
        return DEFAULT_OPEN[0], DEFAULT_OPEN[1], "assumed"
    open_h, open_m, close_h, close_m = (int(value) for value in match.groups())
    if close_h > 24 or open_h > 23 or close_h * 60 + close_m <= open_h * 60 + open_m:
        return DEFAULT_OPEN[0], DEFAULT_OPEN[1], "assumed"
    return f"{open_h:02d}:{open_m:02d}", f"{close_h:02d}:{close_m:02d}", "amap"


def _keep_poi(poi: dict) -> bool:
    first = str(poi.get("typecode") or "").split("|")[0]
    return first.startswith("11") or first.startswith(("1401", "1402", "1403"))


def _normalize_poi(poi: dict, city: str, category: str, collected_at: str) -> dict | None:
    location = _parse_location(str(poi.get("location") or ""))
    if location is None:
        return None
    lon, lat = location
    if not (70 < lon < 140 and 15 < lat < 55):
        return None
    business = poi.get("business") or {}
    open_time, close_time, open_source = _open_hours(business)
    rating_raw = business.get("rating")
    try:
        rating = float(rating_raw) if rating_raw not in (None, "") else None
    except (TypeError, ValueError):
        rating = None
    tags = list(TAGS_BY_CATEGORY.get(category, ["历史"]))
    for raw in str(business.get("keytag") or "").split("|"):
        text = raw.strip()
        if text and text not in tags:
            tags.append(text)
    photos = []
    for photo in poi.get("photos") or []:
        url = str(photo.get("url") or "").strip()
        if not url:
            continue
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        photos.append({"url": url, "title": photo.get("title") or ""})
    photos = photos[:3]
    raw_cost: float | None = None
    if business.get("cost") not in (None, "", []):
        try:
            parsed_cost = float(str(business.get("cost")).replace("¥", "").replace("元", "").strip())
            if parsed_cost > 0:
                raw_cost = parsed_cost
        except ValueError:
            raw_cost = None
    ticket_price, ticket_source, _ = resolve_ticket_price(
        city,
        str(poi.get("name", "")).strip(),
        category,
        amap_type=str(poi.get("type") or ""),
        typecode=str(poi.get("typecode") or ""),
        raw_cost=raw_cost,
    )
    assumed = ["duration_min"]
    if ticket_source not in ("catalog_verified", "web_search_cached", "amap_cost", "free_food"):
        assumed.append("ticket_cny")
    if open_source == "assumed":
        assumed.extend(["open", "close"])
    return {
        "id": f"amap:{poi.get('id', '')}",
        "source": "amap",
        "source_id": str(poi.get("id", "")),
        "name": str(poi.get("name", "")).strip(),
        "city": city,
        "adname": poi.get("adname") or "",
        "address": poi.get("address") or "",
        "lat": lat,
        "lon": lon,
        "category": category,
        "typecode": str(poi.get("typecode") or ""),
        "amap_type": poi.get("type") or "",
        "open": open_time,
        "close": close_time,
        "open_source": open_source,
        "open_raw": business.get("opentime_today") or business.get("opentime_week") or "",
        "duration_min": DURATION_BY_CATEGORY.get(category, 90),
        "ticket_cny": ticket_price,
        "ticket_source": ticket_source,
        "rating": rating,
        "business_area": business.get("business_area") or "",
        "tel": business.get("tel") or "",
        "tags": tags[:8],
        "photo": (photos[0]["url"] if photos else ""),
        "photos": photos,
        "assumed_fields": assumed,
        "collected_at": collected_at,
    }


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def fetch_city_pois(city: str, adcode: str) -> list[dict]:
    """在线抓取单城 POI（6 次高德请求）并写本地缓存；失败返回 []。"""
    collected_at = datetime.now(timezone.utc).isoformat()
    seen: dict[str, dict] = {}
    for keyword, category in POI_QUERIES.items():
        body = _api_get({
            "keywords": keyword,
            "region": adcode,
            "city_limit": "true",
            "page_size": PAGE_SIZE,
            "page_num": 1,
            "show_fields": "business,photos",
        })
        time.sleep(REQUEST_SLEEP)
        if body is None:
            continue
        for poi in body.get("pois") or []:
            if not _keep_poi(poi):
                continue
            item = _normalize_poi(poi, city, category, collected_at)
            if item is None or not item["name"]:
                continue
            seen.setdefault(item["id"], item)
    # 距离中位数 60km 内
    if seen:
        lats = sorted(item["lat"] for item in seen.values())
        lons = sorted(item["lon"] for item in seen.values())
        center = (lats[len(lats) // 2], lons[len(lons) // 2])
        seen = {key: item for key, item in seen.items()
                if haversine_km(center[0], center[1], item["lat"], item["lon"]) <= MAX_BOX_KM}
    # 按类别配额选点，保证兴趣覆盖
    by_category: dict[str, list[dict]] = {}
    for item in seen.values():
        by_category.setdefault(item["category"], []).append(item)
    selected: list[dict] = []
    for category, quota in POI_QUOTA.items():
        items = sorted(by_category.get(category, []), key=lambda item: (-(item.get("rating") or 0), item["name"]))
        selected.extend(items[:quota])
    selected.sort(key=lambda item: (-(item.get("rating") or 0), item["name"]))
    selected = selected[:40]
    if selected:
        _write_json(DATA_DIR / "poi" / f"{adcode}.json", selected)
    return selected


def ensure_city_pois(city: str) -> list[dict]:
    """本地有则读本地；无则在线抓取并缓存。"""
    adcode = _adcode(city)
    if not adcode:
        return []
    path = DATA_DIR / "poi" / f"{adcode}.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
    if not online_enabled():
        return []
    with _lock_for(city):
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        return fetch_city_pois(city, adcode)


def _normalize_hotel(poi: dict, city: str, adcode: str, fallback_level: str) -> dict | None:
    location = _parse_location(str(poi.get("location") or ""))
    if location is None:
        return None
    lon, lat = location
    business = poi.get("business") or {}
    keytag = str(business.get("keytag") or business.get("rectag") or "")
    if any(word in keytag for word in ("豪华", "五星")):
        level = "豪华型"
    elif any(word in keytag for word in ("经济", "快捷", "青年旅舍", "低价")):
        level = "经济型"
    elif any(word in keytag for word in ("舒适", "高档", "四星", "三星", "度假")):
        level = "舒适型"
    else:
        level = fallback_level
    rating_raw = str(business.get("rating") or "").strip()
    try:
        rating = float(rating_raw) if rating_raw else None
    except ValueError:
        rating = None
    photos = poi.get("photos") or []
    return {
        "id": poi.get("id"),
        "name": str(poi.get("name") or "").strip(),
        "city": city,
        "adcode": adcode,
        "level": level,
        "keytag": keytag,
        "rating": rating,
        "address": str(poi.get("address") or ""),
        "tel": str(business.get("tel") or ""),
        "lat": lat,
        "lon": lon,
        "photo": (photos[0].get("url") if photos else ""),
        "source": "amap",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def fetch_city_hotels(city: str, adcode: str) -> list[dict]:
    """在线抓取单城酒店（3 次高德请求）并写缓存；失败返回 []。"""
    hotels: dict[str, dict] = {}
    for fallback_level, keyword in HOTEL_QUERIES.items():
        body = _api_get({
            "keywords": keyword,
            "region": adcode,
            "city_limit": "true",
            "page_size": PAGE_SIZE,
            "page_num": 1,
            "show_fields": "business,photos",
        })
        time.sleep(REQUEST_SLEEP)
        if body is None:
            continue
        for poi in body.get("pois") or []:
            item = _normalize_hotel(poi, city, adcode, fallback_level)
            if item and item["name"]:
                hotels.setdefault(item["id"], item)
    by_level: dict[str, list[dict]] = {"经济型": [], "舒适型": [], "豪华型": []}
    for item in hotels.values():
        by_level.setdefault(item["level"], []).append(item)
    selected: list[dict] = []
    for level, items in by_level.items():
        items.sort(key=lambda item: (-(item.get("rating") or 0), item["name"]))
        selected.extend(items[: HOTEL_LEVEL_CAPS.get(level, 8)])
    selected.sort(key=lambda item: (item["level"], -(item.get("rating") or 0), item["name"]))
    if selected:
        _write_json(DATA_DIR / "hotels" / f"{adcode}.json", selected)
    return selected


def ensure_city_hotels(city: str) -> list[dict]:
    adcode = _adcode(city)
    if not adcode:
        return []
    path = DATA_DIR / "hotels" / f"{adcode}.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
    if not online_enabled():
        return []
    with _lock_for(city, hotel=True):
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        return fetch_city_hotels(city, adcode)
