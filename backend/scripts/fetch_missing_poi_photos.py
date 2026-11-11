# -*- coding: utf-8 -*-
"""给仍缺图的高德 POI 用「POI 详情」接口补照片（覆盖更全）。

流程：遍历本地 58 城非美食 POI，对没有 photo 的点位调用
`/v5/place/detail?id=<source_id>&show_fields=photos`，有图则写回 photo/photos。
用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/fetch_missing_poi_photos.py
    python backend/scripts/fetch_missing_poi_photos.py --cities 北京 大理
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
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

API_URL = "https://restapi.amap.com/v5/place/detail"
KEY = os.getenv("AMAP_API_KEY", "")
REQUEST_SLEEP = 0.25


def fetch_detail_photos(poi_id: str) -> list[dict]:
    try:
        body = requests.get(
            API_URL,
            params={"key": KEY, "id": poi_id, "show_fields": "photos"},
            timeout=20,
        ).json()
    except (requests.RequestException, ValueError):
        return []
    if body.get("status") != "1":
        return []
    pois = body.get("pois") or []
    if not pois:
        return []
    photos = []
    for photo in pois[0].get("photos") or []:
        url = str(photo.get("url") or "").strip()
        if not url:
            continue
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        photos.append({"url": url, "title": photo.get("title") or ""})
    return photos[:3]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", nargs="*", default=None)
    args = parser.parse_args()
    if not KEY:
        print("AMAP_API_KEY 未配置")
        return 1
    cities = json.loads(CITIES_LOCAL.read_text(encoding="utf-8")).get("cities") or []
    if args.cities:
        cities = [item for item in cities if item["city"] in args.cities]
    total_updated = 0
    total_missing = 0
    for index, item in enumerate(cities, start=1):
        path = POI_DIR / f"{item['adcode']}.json"
        if not path.exists():
            continue
        pois = json.loads(path.read_text(encoding="utf-8"))
        updated = 0
        missing = 0
        for poi in pois:
            if poi.get("category") == "food" or poi.get("photo"):
                continue
            missing += 1
            poi_id = str(poi.get("source_id") or str(poi.get("id", "")).replace("amap:", ""))
            if not poi_id:
                continue
            photos = fetch_detail_photos(poi_id)
            time.sleep(REQUEST_SLEEP)
            if not photos:
                continue
            poi["photo"] = photos[0]["url"]
            poi["photos"] = photos
            updated += 1
        if updated:
            path.write_text(json.dumps(pois, ensure_ascii=False, indent=1), encoding="utf-8")
        total_updated += updated
        total_missing += missing
        print(f"[{index}/{len(cities)}] {item['city']}: 缺图 {missing}，补上 {updated}")
    print(f"\n完成：缺图 {total_missing}，本次补上 {total_updated}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
