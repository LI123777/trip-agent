"""POI 检索工具（本地高德 POI 2.0 数据，GCJ-02 坐标）。"""
from __future__ import annotations

import json
from pathlib import Path

from app.config import DATA_DIR
from app.poi_catalog import city_file_map
from app.tools.base import ToolResult, error


def load_city_pois(city: str) -> list[dict]:
    filename = city_file_map().get(city)
    if filename is None:
        # 允许直接传数据文件名（adcode / 110000.json）
        candidate = city if city.endswith(".json") else f"{city}.json"
        filename = candidate if (DATA_DIR / "poi" / candidate).exists() else None
    if filename is None:
        return []
    path = Path(DATA_DIR) / "poi" / filename
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
    # 全国扩展城市：本地缺失时按需在线抓取并缓存（测试可设 ONLINE_CITY_DATA=0 关闭）
    try:
        from app.data.online_fetch import ensure_city_pois

        return ensure_city_pois(city)
    except Exception:  # noqa: BLE001
        return []


def select_candidates(pois: list[dict], request: dict, limit: int = 15) -> list[dict]:
    """按兴趣匹配度 + 评分排序，返回候选 POI。"""
    interests = set(request.get("interests") or [])
    ranked = sorted(
        pois,
        key=lambda poi: (
            -len(interests & set(poi.get("tags") or [])),
            -(poi.get("rating") or 0),
            poi.get("name") or "",
        ),
    )
    return ranked[:limit]


def compact(poi: dict) -> dict:
    return {
        "poi_id": poi["id"],
        "name": poi["name"],
        "category": poi.get("category"),
        "open": poi.get("open"),
        "close": poi.get("close"),
        "duration_min": poi.get("duration_min"),
        "ticket_cny": poi.get("ticket_cny"),
        "rating": poi.get("rating"),
        "tags": (poi.get("tags") or [])[:4],
    }


async def poi_search(city: str, category: str | None = None, limit: int = 10) -> ToolResult:
    pois = load_city_pois(city)
    if not pois:
        return error("not_found", f"no POI data for {city}（先运行 backend/scripts/fetch_pois.py）")
    if category:
        pois = [poi for poi in pois if poi.get("category") == category]
    if not pois:
        return error("empty", f"no candidate for {city}/{category}")
    return ToolResult(ok=True, data=pois[:limit])


async def poi_search_for_request(request: dict, limit: int = 15) -> ToolResult:
    """按用户请求（城市 + 兴趣）返回候选 POI，供工具层/评测使用。"""
    city = request.get("city")
    if not city:
        return error("bad_data", "missing city")
    pois = load_city_pois(city)
    if not pois:
        return error("not_found", f"no POI data for {city}")
    return ToolResult(ok=True, data=select_candidates(pois, request, limit=limit))
