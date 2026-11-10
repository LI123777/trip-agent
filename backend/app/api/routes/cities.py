"""城市目录 API：前端城市选择器用。"""
from __future__ import annotations

from fastapi import APIRouter

from app.poi_catalog import load_city_catalog
from app.tools.poi_search import load_city_pois

router = APIRouter(tags=["cities"])


@router.get("/cities")
async def list_cities() -> dict:
    items = []
    provinces: dict[str, list[str]] = {}
    for entry in load_city_catalog():
        pois = load_city_pois(entry["city"])
        categories: dict[str, int] = {}
        for poi in pois:
            category = poi.get("category") or "attraction"
            categories[category] = categories.get(category, 0) + 1
        item = {
            "province": entry.get("province", ""),
            "city": entry["city"],
            "adcode": entry["adcode"],
            "poi_count": len(pois),
            "categories": categories,
        }
        items.append(item)
        provinces.setdefault(item["province"], []).append(item["city"])
    return {"total": len(items), "provinces": provinces, "cities": items}
