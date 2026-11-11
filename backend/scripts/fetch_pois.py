# -*- coding: utf-8 -*-
"""高德 POI 2.0 抓取 → 标准化 POI 库（支持多城市，城市清单见 data/cities.json）。

产出：
- backend/data/poi/{adcode}.json      标准化 POI 列表（如 110000.json）
- backend/data/raw/*.json            原始响应缓存（可复现）
- backend/data/poi/_quality_report.md

用法（conda activate trip-agent 后）：
    cd D:\agent_program\trip-agent
    python backend/scripts/fetch_pois.py                 # 抓 cities.json 里全部城市（已存在则覆盖）
    python backend/scripts/fetch_pois.py --cities 北京 成都  # 只抓指定城市
"""
from __future__ import annotations

import argparse
import json
import math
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
RAW_DIR = DATA_DIR / "raw"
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
CITY_CENTERS = {"北京": (39.9042, 116.4074), "成都": (30.5728, 104.0668)}
MAX_CENTER_RADIUS_KM = 40.0  # 过滤远郊日游景点，保证市内行程可排
QUERIES = ["景点", "博物馆", "公园", "名胜古迹"]
CATEGORY_BY_QUERY = {"景点": "attraction", "博物馆": "museum", "公园": "park", "名胜古迹": "attraction"}
PAGE_SIZE = 25
MAX_PAGES = 2
TARGET_PER_CITY = 40
REQUEST_SLEEP = 0.35

# 14 类里只保留博物馆/展览馆/美术馆，剔除学校等
ALLOWED_14_PREFIXES = ("1401", "1402", "1403")
CATEGORY_QUOTA = {"attraction": 22, "museum": 8, "park": 10}
DURATION_BY_CATEGORY = {"attraction": 120, "museum": 150, "park": 90}
TICKET_BY_CATEGORY = {"attraction": 50, "museum": 60, "park": 0}
DEFAULT_OPEN = ("09:00", "17:00")


def api_get(params: dict) -> dict | None:
    full = {"key": KEY, **params}
    try:
        response = requests.get(API_URL, params=full, timeout=15)
    except requests.RequestException as exc:
        print(f"  [warn] request failed: {type(exc).__name__}: {exc}")
        return None
    try:
        body = response.json()
    except ValueError:
        print(f"  [warn] non-json response: {response.text[:120]}")
        return None
    if body.get("status") != "1":
        print(f"  [warn] amap status={body.get('status')} info={body.get('info')}")
        return None
    return body


def save_raw(city_code: str, query: str, page: int, params: dict, body: dict) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "request": {"url": API_URL, "params": {k: v for k, v in params.items() if k != "key"}},
        "response": body,
    }
    path = RAW_DIR / f"amap_{city_code}_{query}_p{page}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def parse_location(location: str) -> tuple[float, float] | None:
    """Amap location = 'lon,lat'（GCJ-02 坐标）。"""
    try:
        lon_text, lat_text = location.split(",")
        return float(lon_text), float(lat_text)
    except (ValueError, AttributeError):
        return None


def parse_open_hours(business: dict) -> tuple[str, str, str]:
    """返回 (open, close, open_source)。解析失败时标记 assumed。"""
    raw = " ".join(str(business.get(key) or "") for key in ("opentime_today", "opentime_week"))
    if not raw.strip():
        return DEFAULT_OPEN[0], DEFAULT_OPEN[1], "assumed"
    if "24小时" in raw or "00:00-24:00" in raw:
        return "00:00", "23:59", "amap"
    match = re.search(r"(\d{1,2}):(\d{2})\s*[-–~至]\s*(\d{1,2}):(\d{2})", raw)
    if not match:
        return DEFAULT_OPEN[0], DEFAULT_OPEN[1], "assumed"
    open_h, open_m, close_h, close_m = (int(value) for value in match.groups())
    if close_h > 24 or open_h > 23:
        return DEFAULT_OPEN[0], DEFAULT_OPEN[1], "assumed"
    if close_h * 60 + close_m <= open_h * 60 + open_m:  # 跨天营业，暂按假设处理
        return DEFAULT_OPEN[0], DEFAULT_OPEN[1], "assumed"
    return f"{open_h:02d}:{open_m:02d}", f"{close_h:02d}:{close_m:02d}", "amap"


def extract_tags(poi: dict, query: str) -> list[str]:
    tags: list[str] = []
    for raw in (poi.get("type") or "").replace("|", ";").split(";"):
        text = raw.strip()
        if text and text not in tags:
            tags.append(text)
    business = poi.get("business") or {}
    for key in ("keytag", "rectag"):
        for raw in str(business.get(key) or "").split("|"):
            text = raw.strip()
            if text and text not in tags:
                tags.append(text)
    category = CATEGORY_BY_QUERY.get(query)
    if category and category not in tags:
        tags.append(category)
    return tags[:8]


def keep_poi(poi: dict) -> bool:
    first = str(poi.get("typecode") or "").split("|")[0]
    if first.startswith("11"):
        return True
    return first.startswith(ALLOWED_14_PREFIXES)


def normalize(poi: dict, city: str, query: str, collected_at: str) -> dict | None:
    location = parse_location(poi.get("location") or "")
    if location is None:
        return None
    lon, lat = location
    if not (70 < lon < 140 and 15 < lat < 55):
        return None
    business = poi.get("business") or {}
    category = CATEGORY_BY_QUERY.get(query, "attraction")
    open_time, close_time, open_source = parse_open_hours(business)
    rating_raw = business.get("rating")
    try:
        rating = float(rating_raw) if rating_raw not in (None, "") else None
    except (TypeError, ValueError):
        rating = None

    assumed_fields = ["duration_min", "ticket_cny"]
    if open_source == "assumed":
        assumed_fields.extend(["open", "close"])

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
        "duration_min": DURATION_BY_CATEGORY[category],
        "ticket_cny": TICKET_BY_CATEGORY[category],
        "rating": rating,
        "business_area": business.get("business_area") or "",
        "tel": business.get("tel") or "",
        "tags": extract_tags(poi, query),
        "assumed_fields": assumed_fields,
        "collected_at": collected_at,
    }


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def fetch_city(city: str, city_code: str) -> list[dict]:
    print(f"\n=== {city}（adcode={city_code}）===")
    collected_at = datetime.now(timezone.utc).isoformat()
    seen: dict[str, dict] = {}
    for query in QUERIES:
        for page in range(1, MAX_PAGES + 1):
            params = {
                "keywords": query,
                "region": city_code,
                "city_limit": "true",
                "page_size": PAGE_SIZE,
                "page_num": page,
                "show_fields": "business",
            }
            body = api_get(params)
            time.sleep(REQUEST_SLEEP)
            if body is None:
                break
            save_raw(city_code, query, page, params, body)
            pois = body.get("pois") or []
            print(f"  {query} 第{page}页: {len(pois)} 条")
            if not pois:
                break
            for poi in pois:
                if not keep_poi(poi):
                    continue
                item = normalize(poi, city, query, collected_at)
                if item and item["id"] not in seen:
                    seen[item["id"]] = item
            if len(pois) < PAGE_SIZE:
                break
    all_pois = list(seen.values())
    center = CITY_CENTERS.get(city)
    if center is None and all_pois:
        # 未知城市：用已抓 POI 的中位坐标近似市中心，过滤远郊
        lats = sorted(poi["lat"] for poi in all_pois)
        lons = sorted(poi["lon"] for poi in all_pois)
        center = (lats[len(lats) // 2], lons[len(lons) // 2])
    if center is not None:
        before = len(all_pois)
        all_pois = [
            poi
            for poi in all_pois
            if haversine_km(center[0], center[1], poi["lat"], poi["lon"]) <= MAX_CENTER_RADIUS_KM
        ]
        print(f"  距市中心 >{MAX_CENTER_RADIUS_KM:.0f}km 过滤: {before - len(all_pois)} 条")
    selected: list[dict] = []
    for category, quota in CATEGORY_QUOTA.items():
        bucket = sorted(
            (poi for poi in all_pois if poi["category"] == category),
            key=lambda poi: (-(poi.get("rating") or 0), poi["name"]),
        )
        selected.extend(bucket[:quota])
    selected_ids = {poi["id"] for poi in selected}
    rest = sorted(
        (poi for poi in all_pois if poi["id"] not in selected_ids),
        key=lambda poi: (-(poi.get("rating") or 0), poi["name"]),
    )
    selected.extend(rest[: max(0, TARGET_PER_CITY - len(selected))])
    selected = selected[:TARGET_PER_CITY]
    selected.sort(key=lambda poi: (-(poi.get("rating") or 0), poi["name"]))
    print(f"  去重后候选 {len(all_pois)} 条 -> 输出 {len(selected)} 条")
    return selected


def write_quality_report(poi_by_city: dict[str, list[dict]]) -> None:
    lines = ["# POI 数据质量报告", "", f"生成时间: {datetime.now(timezone.utc).isoformat()}", ""]
    for city, pois in poi_by_city.items():
        total = len(pois)
        categorized: dict[str, int] = {}
        open_parsed = 0
        rating_covered = 0
        for poi in pois:
            categorized[poi["category"]] = categorized.get(poi["category"], 0) + 1
            if poi.get("open_source") == "amap":
                open_parsed += 1
            if poi.get("rating") is not None:
                rating_covered += 1
        lines.append(f"## {city}")
        lines.append(f"- POI 数: {total}")
        lines.append(f"- 类别分布: {categorized}")
        lines.append(f"- 已过滤距市中心 >{MAX_CENTER_RADIUS_KM:.0f}km 的 POI（长城/古镇等远郊日游景点）")
        if total:
            lines.append(f"- 营业时间来自高德: {open_parsed}/{total} ({open_parsed / total * 100:.1f}%)，其余为假设 09:00-17:00")
        lines.append(f"- 评分覆盖: {rating_covered}/{total}")
        lines.append("- 说明: duration_min / ticket_cny 为启发式假设（assumed_fields 已标注）；坐标为 GCJ-02")
        lines.append("")
    report_path = POI_DIR / "_quality_report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n质量报告: {report_path}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", nargs="*", default=None, help="只抓这些城市（默认 cities.json 全部）")
    args = parser.parse_args()
    if not KEY:
        print("AMAP_API_KEY 未配置（.env）")
        return 1
    POI_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    poi_by_city: dict[str, list[dict]] = {}
    city_items = [item for item in load_city_items() if not args.cities or item["city"] in args.cities]
    for index, item in enumerate(city_items, start=1):
        city, city_code = item["city"], item["adcode"]
        print(f"\n[{index}/{len(city_items)}] {city}（{item.get('province', '')}）")
        pois = fetch_city(city, city_code)
        poi_by_city[city] = pois
        path = POI_DIR / f"{city_code}.json"
        path.write_text(json.dumps(pois, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  已写入: {path.name}（{len(pois)} 条）")
    write_quality_report(poi_by_city)
    print("\n完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

