# -*- coding: utf-8 -*-
"""高德 POI 酒店名录抓取：按档次查真实酒店名称/评分/地址，供前端选择与费用估算。

产出：
- backend/data/hotels/{adcode}.json   每城酒店（经济型/舒适型/豪华型，各取评分最高若干）
- backend/data/hotels/_quality_report.md
原始响应缓存：backend/data/raw/hotel_{adcode}_{keyword}.json

用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/fetch_hotels.py                 # 全部城市
    python backend/scripts/fetch_hotels.py --cities 北京 成都
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
BACKEND = PROJECT / "backend"
DATA_DIR = BACKEND / "data"
HOTEL_DIR = DATA_DIR / "hotels"
RAW_DIR = DATA_DIR / "raw"
CITIES_FILE = DATA_DIR / "cities_local.json"

sys.path.insert(0, str(BACKEND))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from dotenv import load_dotenv  # noqa: E402

load_dotenv(PROJECT / ".env", override=True)

import requests  # noqa: E402

API_URL = "https://restapi.amap.com/v5/place/text"
KEY = os.getenv("AMAP_API_KEY", "")
REQUEST_SLEEP = 0.3
PAGE_SIZE = 25
MAX_PER_LEVEL = 8
MAX_RADIUS_KM = 25.0

QUERIES = {
    "经济型": "经济型酒店",
    "舒适型": "舒适型酒店",
    "豪华型": "豪华酒店",
}


def load_city_items() -> list[dict]:
    payload = json.loads(CITIES_FILE.read_text(encoding="utf-8"))
    return list(payload.get("cities") or [])


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def city_center(poi_path: Path) -> tuple[float, float] | None:
    if not poi_path.exists():
        return None
    pois = json.loads(poi_path.read_text(encoding="utf-8"))
    lats = sorted(float(item["lat"]) for item in pois if item.get("lat") is not None)
    lons = sorted(float(item["lon"]) for item in pois if item.get("lon") is not None)
    if not lats or not lons:
        return None
    return lats[len(lats) // 2], lons[len(lons) // 2]


def classify(keytag: str, fallback: str) -> str:
    tag = keytag or ""
    if any(word in tag for word in ("豪华", "五星")):
        return "豪华型"
    if any(word in tag for word in ("经济", "快捷", "青年旅舍", "低价")):
        return "经济型"
    if any(word in tag for word in ("舒适", "高档", "四星", "三星", "度假")):
        return "舒适型"
    return fallback


def fetch_city(city: str, adcode: str, center: tuple[float, float] | None) -> list[dict]:
    hotels: dict[str, dict] = {}
    now = datetime.now(timezone.utc).isoformat()
    for level, keyword in QUERIES.items():
        params = {
            "key": KEY,
            "keywords": keyword,
            "region": adcode,
            "city_limit": "true",
            "page_size": PAGE_SIZE,
            "page_num": 1,
            "show_fields": "business,photos",
        }
        try:
            response = requests.get(API_URL, params=params, timeout=20)
            body = response.json()
        except (requests.RequestException, ValueError) as exc:
            print(f"  [warn] {city} {keyword}: {type(exc).__name__}: {exc}")
            continue
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        (RAW_DIR / f"hotel_{adcode}_{keyword}.json").write_text(
            json.dumps(body, ensure_ascii=False), encoding="utf-8"
        )
        if body.get("status") != "1":
            print(f"  [warn] {city} {keyword}: amap status={body.get('status')} {body.get('info')}")
            continue
        count = 0
        for poi in body.get("pois") or []:
            name = str(poi.get("name") or "").strip()
            location = str(poi.get("location") or "")
            if not name or "," not in location or poi.get("id") in hotels:
                continue
            lon_text, lat_text = location.split(",", 1)
            try:
                lon, lat = float(lon_text), float(lat_text)
            except ValueError:
                continue
            if center is not None and haversine_km(center[0], center[1], lat, lon) > MAX_RADIUS_KM:
                continue
            business = poi.get("business") or {}
            keytag = str(business.get("keytag") or business.get("rectag") or "")
            rating_text = str(business.get("rating") or "").strip()
            rating = float(rating_text) if rating_text else None
            photos = poi.get("photos") or []
            hotels[poi.get("id")] = {
                "id": poi.get("id"),
                "name": name,
                "city": city,
                "adcode": adcode,
                "level": classify(keytag, level),
                "keytag": keytag,
                "rating": rating,
                "address": str(poi.get("address") or ""),
                "tel": str(business.get("tel") or ""),
                "lat": lat,
                "lon": lon,
                "photo": (photos[0].get("url") if photos else ""),
                "source": "amap",
                "fetched_at": now,
            }
            count += 1
        print(f"  {keyword}: +{count}")
        time.sleep(REQUEST_SLEEP)
    # 每个档次按评分取前 N
    by_level: dict[str, list[dict]] = {"经济型": [], "舒适型": [], "豪华型": []}
    for hotel in hotels.values():
        by_level.setdefault(hotel["level"], []).append(hotel)
    selected: list[dict] = []
    for level, items in by_level.items():
        items.sort(key=lambda item: (-(item.get("rating") or 0), item["name"]))
        selected.extend(items[:MAX_PER_LEVEL])
    selected.sort(key=lambda item: (item["level"], -(item.get("rating") or 0), item["name"]))
    return selected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", nargs="*", default=None)
    args = parser.parse_args()
    if not KEY:
        print("AMAP_API_KEY 未配置")
        return 1
    HOTEL_DIR.mkdir(parents=True, exist_ok=True)
    items = [item for item in load_city_items() if not args.cities or item["city"] in args.cities]
    report = ["# 酒店名录质量报告", "", f"生成时间: {datetime.now(timezone.utc).isoformat()}", ""]
    total = 0
    for index, item in enumerate(items, start=1):
        city, adcode = item["city"], item["adcode"]
        print(f"\n[{index}/{len(items)}] {city}")
        center = city_center(DATA_DIR / "poi" / f"{adcode}.json")
        hotels = fetch_city(city, adcode, center)
        (HOTEL_DIR / f"{adcode}.json").write_text(
            json.dumps(hotels, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        counts = {level: sum(1 for h in hotels if h["level"] == level) for level in ("经济型", "舒适型", "豪华型")}
        report.append(f"## {city}（{adcode}）")
        report.append(f"- 酒店数：{len(hotels)}，档次分布：{counts}")
        report.append("")
        total += len(hotels)
        print(f"  输出 {len(hotels)} 家：{counts}")
    (HOTEL_DIR / "_quality_report.md").write_text("\n".join(report), encoding="utf-8")
    print(f"\n完成：{len(items)} 城，{total} 家酒店")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

