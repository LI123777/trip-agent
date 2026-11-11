# -*- coding: utf-8 -*-
"""给本地 58 城景点 POI 补充高德照片（photo / photos 字段）。

做法：按城市用高德 POI 搜索（show_fields=business,photos）重新拉取非美食类关键词，
按 POI id 与现有 data/poi/{adcode}.json 匹配，写入首图 photo + 最多 3 张 photos。
不覆盖已有字段，只补图片；美食不取图（只出现在餐饮建议）。

用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/fetch_poi_photos.py            # 全部本地 58 城
    python backend/scripts/fetch_poi_photos.py --cities 北京 大理
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
BACKEND = PROJECT / "backend"
DATA_DIR = BACKEND / "data"
POI_DIR = DATA_DIR / "poi"
CITIES_LOCAL = DATA_DIR / "cities_local.json"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from dotenv import load_dotenv  # noqa: E402

load_dotenv(PROJECT / ".env", override=True)

import requests  # noqa: E402

API_URL = "https://restapi.amap.com/v5/place/text"
KEY = os.getenv("AMAP_API_KEY", "")
QUERIES = ["景点", "博物馆", "公园", "名胜古迹", "美术馆", "夜景", "景区"]
PAGE_SIZE = 25
REQUEST_SLEEP = 0.25


def fetch_city_photos(city: str, adcode: str, pages: list[int]) -> int:
    photos: dict[str, list[dict]] = {}
    for keyword in QUERIES:
        for page in pages:
            params = {
                "key": KEY,
                "keywords": keyword,
                "region": adcode,
                "city_limit": "true",
                "page_size": PAGE_SIZE,
                "page_num": page,
                "show_fields": "business,photos",
            }
            try:
                body = requests.get(API_URL, params=params, timeout=20).json()
            except (requests.RequestException, ValueError):
                print(f"  [warn] {city} {keyword} page{page}")
                continue
            finally:
                time.sleep(REQUEST_SLEEP)
            if body.get("status") != "1":
                continue
            for poi in body.get("pois") or []:
                poi_id = str(poi.get("id") or "")
                items = []
                for photo in poi.get("photos") or []:
                    url = str(photo.get("url") or "").strip()
                    if not url:
                        continue
                    if url.startswith("http://"):
                        url = "https://" + url[len("http://"):]
                    items.append({"url": url, "title": photo.get("title") or ""})
                if poi_id and items:
                    photos[poi_id] = items[:3]

    path = POI_DIR / f"{adcode}.json"
    if not path.exists():
        return 0
    pois = json.loads(path.read_text(encoding="utf-8"))
    updated = 0
    for poi in pois:
        if poi.get("category") == "food":
            continue
        poi_id = str(poi.get("source_id") or str(poi.get("id") or "").replace("amap:", ""))
        items = photos.get(poi_id)
        if not items:
            continue
        poi["photo"] = items[0]["url"]
        poi["photos"] = items
        poi["photo_updated_at"] = datetime.now(timezone.utc).isoformat()
        updated += 1
    if updated:
        path.write_text(json.dumps(pois, ensure_ascii=False, indent=1), encoding="utf-8")
    return updated


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", nargs="*", default=None)
    parser.add_argument("--pages", nargs="+", type=int, default=[1], help="高德搜索页码，如 --pages 1 2")
    args = parser.parse_args()
    if not KEY:
        print("AMAP_API_KEY 未配置")
        return 1
    cities = json.loads(CITIES_LOCAL.read_text(encoding="utf-8")).get("cities") or []
    if args.cities:
        cities = [item for item in cities if item["city"] in args.cities]
    total = 0
    for index, item in enumerate(cities, start=1):
        updated = fetch_city_photos(item["city"], item["adcode"], args.pages)
        total += updated
        print(f"[{index}/{len(cities)}] {item['city']}: 补充图片 {updated} 个 POI")
    print(f"\n完成：{len(cities)} 城，共补充 {total} 个 POI 图片")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
