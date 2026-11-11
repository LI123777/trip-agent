"""城市目录 API：前端城市选择器用（全国地级市 + 本地数据标记）。"""
from __future__ import annotations

import json

from fastapi import APIRouter

from app.config import DATA_DIR
from app.poi_catalog import load_city_catalog

router = APIRouter(tags=["cities"])


def _local_counts(adcode: str) -> tuple[int, dict, int]:
    poi_path = DATA_DIR / "poi" / f"{adcode}.json"
    hotel_path = DATA_DIR / "hotels" / f"{adcode}.json"
    poi_count = 0
    categories: dict[str, int] = {}
    if poi_path.exists():
        try:
            pois = json.loads(poi_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pois = []
        poi_count = len(pois)
        for poi in pois:
            category = poi.get("category") or "attraction"
            categories[category] = categories.get(category, 0) + 1
    hotel_count = 0
    if hotel_path.exists():
        try:
            hotel_count = len(json.loads(hotel_path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            hotel_count = 0
    return poi_count, categories, hotel_count


@router.get("/cities")
async def list_cities() -> dict:
    items = []
    provinces: dict[str, list[str]] = {}
    for entry in load_city_catalog():
        poi_count, categories, hotel_count = _local_counts(entry["adcode"])
        item = {
            "province": entry.get("province", ""),
            "city": entry["city"],
            "adcode": entry["adcode"],
            "local_data": bool(poi_count),
            "poi_count": poi_count,
            "hotel_count": hotel_count,
            "categories": categories,
        }
        items.append(item)
        provinces.setdefault(item["province"], []).append(item["city"])
    return {
        "total": len(items),
        "local_total": sum(1 for item in items if item["local_data"]),
        "provinces": provinces,
        "cities": items,
    }
