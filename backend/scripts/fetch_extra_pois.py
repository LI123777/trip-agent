# -*- coding: utf-8 -*-
"""补充 POI 数据：美食 / 艺术 / 夜景（高德 POI 2.0），合并进各城 POI 库。

用法（conda activate trip-agent 后）：
    cd D:\agent_program\trip-agent
    python backend/scripts/fetch_extra_pois.py                # cities.json 全部城市
    python backend/scripts/fetch_extra_pois.py --cities 北京 成都
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
BACKEND = PROJECT / "backend"
DATA_DIR = BACKEND / "data"
POI_DIR = DATA_DIR / "poi"
CITIES_FILE = DATA_DIR / "cities_local.json"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from dotenv import load_dotenv  # noqa: E402

load_dotenv(PROJECT / ".env", override=True)

import requests  # noqa: E402

API_URL = "https://restapi.amap.com/v5/place/text"
KEY = os.getenv("AMAP_API_KEY", "")


def load_city_items() -> list[dict]:
    if CITIES_FILE.exists():
        payload = json.loads(CITIES_FILE.read_text(encoding="utf-8"))
        return list(payload.get("cities") or [])
    return [{"province": "北京", "city": "北京", "adcode": "110000"},
            {"province": "四川", "city": "成都", "adcode": "510100"}]


CITIES = {item["city"]: item["adcode"] for item in load_city_items()}
CITY_FILES = {item["city"]: f"{item['adcode']}.json" for item in load_city_items()}
CITY_CENTERS = {"北京": (39.9042, 116.4074), "成都": (30.5728, 104.0668)}
MAX_CENTER_RADIUS_KM = 40.0
CATEGORY_CAPS = {"attraction": 22, "museum": 8, "park": 10, "food": 12, "art": 8, "night": 8}
CATEGORY_INTEREST = {"food": "美食", "art": "艺术", "night": "夜景"}

QUERIES = [
    {"keywords": "美食", "category": "food", "duration": 60, "ticket": 0, "quota": 8},
    {"keywords": "小吃", "category": "food", "duration": 60, "ticket": 0, "quota": 4},
    {"keywords": "美术馆", "category": "art", "duration": 90, "ticket": 40, "quota": 8},
    {"keywords": "艺术馆", "category": "art", "duration": 90, "ticket": 40, "quota": 4},
    {"keywords": "夜景", "category": "night", "duration": 90, "ticket": 30, "quota": 8},
    {"keywords": "观景台", "category": "night", "duration": 90, "ticket": 30, "quota": 4},
]


def api_get(params: dict) -> dict | None:
    try:
        response = requests.get(API_URL, params={"key": KEY, **params}, timeout=15)
        body = response.json()
    except (requests.RequestException, ValueError) as exc:
        print(f"  [warn] {type(exc).__name__}: {exc}")
        return None
    if body.get("status") != "1":
        print(f"  [warn] amap status={body.get('status')} info={body.get('info')}")
        return None
    return body


def keep(poi: dict, category: str) -> bool:
    typecode = str(poi.get("typecode") or "")
    type_text = str(poi.get("type") or "")
    if category == "food":
        return typecode.startswith("05") or "餐饮" in type_text
    if category == "art":
        return ("美术" in type_text or "艺术" in type_text or "展览" in type_text
                or typecode.startswith("1403") or typecode.startswith("1402"))
    if category == "night":
        return "夜景" in type_text or "观景" in type_text or typecode.startswith("11")
    return False


def parse_open(business: dict, category: str) -> tuple[str, str, str]:
    raw = " ".join(str(business.get(key) or "") for key in ("opentime_today", "opentime_week"))
    default = ("10:00", "22:00") if category == "food" else ("09:00", "17:00")
    if not raw.strip():
        return default[0], default[1], "assumed"
    if "24小时" in raw:
        return "00:00", "23:59", "amap"
    match = re.search(r"(\d{1,2}):(\d{2})\s*[-–~至]\s*(\d{1,2}):(\d{2})", raw)
    if not match:
        return default[0], default[1], "assumed"
    open_h, open_m, close_h, close_m = (int(value) for value in match.groups())
    if open_h > 23 or close_h > 24 or close_h * 60 + close_m <= open_h * 60 + open_m:
        return default[0], default[1], "assumed"
    return f"{open_h:02d}:{open_m:02d}", f"{close_h:02d}:{close_m:02d}", "amap"


def normalize(poi: dict, city: str, category: str, duration: int, ticket: int, now: str) -> dict | None:
    try:
        lon_text, lat_text = str(poi.get("location") or "").split(",")
        lon, lat = float(lon_text), float(lat_text)
    except ValueError:
        return None
    if not (70 < lon < 140 and 15 < lat < 55):
        return None
    business = poi.get("business") or {}
    open_time, close_time, open_source = parse_open(business, category)
    try:
        rating = float(business.get("rating")) if business.get("rating") not in (None, "") else None
    except (TypeError, ValueError):
        rating = None
    tags: list[str] = []
    for raw in (poi.get("type") or "").replace("|", ";").split(";"):
        text = raw.strip()
        if text and text not in tags:
            tags.append(text)
    for key in ("keytag", "rectag"):
        for raw in str(business.get(key) or "").split("|"):
            text = raw.strip()
            if text and text not in tags:
                tags.append(text)
    interest = CATEGORY_INTEREST.get(category)
    if interest and interest not in tags:
        tags.append(interest)
    assumed = ["duration_min", "ticket_cny"]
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
        "duration_min": duration,
        "ticket_cny": ticket,
        "rating": rating,
        "business_area": business.get("business_area") or "",
        "tel": business.get("tel") or "",
        "tags": tags[:8],
        "assumed_fields": assumed,
        "collected_at": now,
    }


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    import math

    radius = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def trim_city(merged: list[dict], city: str) -> list[dict]:
    """按类别配额 + 距市中心半径收敛，保证数据规模可复现。"""
    center = CITY_CENTERS.get(city)
    if center is None and merged:
        lats = sorted(poi["lat"] for poi in merged)
        lons = sorted(poi["lon"] for poi in merged)
        center = (lats[len(lats) // 2], lons[len(lons) // 2])
    kept: list[dict] = []
    by_category: dict[str, list[dict]] = {}
    for poi in merged:
        if center is not None and _distance_km(center[0], center[1], poi["lat"], poi["lon"]) > MAX_CENTER_RADIUS_KM:
            continue
        by_category.setdefault(poi.get("category") or "attraction", []).append(poi)
    for category, items in by_category.items():
        items.sort(key=lambda poi: (-(poi.get("rating") or 0), poi["name"]))
        kept.extend(items[: CATEGORY_CAPS.get(category, 10)])
    kept.sort(key=lambda poi: (-(poi.get("rating") or 0), poi["name"]))
    return kept


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", nargs="*", default=None, help="只处理这些城市（默认 cities.json 全部）")
    args = parser.parse_args()
    if not KEY:
        print("AMAP_API_KEY 未配置")
        return 1
    now = datetime.now(timezone.utc).isoformat()
    total_added = 0
    city_items = [item for item in load_city_items() if not args.cities or item["city"] in args.cities]
    for index, item in enumerate(city_items, start=1):
        city, adcode = item["city"], item["adcode"]
        path = POI_DIR / f"{adcode}.json"
        existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        seen = {poi["id"] for poi in existing}
        added_this_city: list[dict] = []
        print(f"\n[{index}/{len(city_items)}] === {city}（{item.get('province', '')}）===")
        for query in QUERIES:
            params = {
                "keywords": query["keywords"],
                "region": adcode,
                "city_limit": "true",
                "page_size": 25,
                "page_num": 1,
                "show_fields": "business",
            }
            body = api_get(params)
            time.sleep(0.3)
            if body is None:
                continue
            pois = body.get("pois") or []
            count = 0
            for poi in pois:
                if not keep(poi, query["category"]):
                    continue
                item = normalize(poi, city, query["category"], query["duration"], query["ticket"], now)
                if item is None or item["id"] in seen:
                    continue
                seen.add(item["id"])
                added_this_city.append(item)
                count += 1
                if count >= query["quota"]:
                    break
            print(f"  {query['keywords']}: +{count} 条")
        if added_this_city:
            merged = trim_city(existing + added_this_city, city)
            path.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
            total_added += len(added_this_city)
        print(f"  合并后 {len(existing) + len(added_this_city)} 条（未裁剪）")
    print(f"\n共补充 {total_added} 条（美食/艺术/夜景）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

