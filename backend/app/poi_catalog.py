"""城市目录：读取 data/cities.json，提供城市 -> adcode / POI 文件名映射。"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.config import DATA_DIR

CITIES_FILE = DATA_DIR / "cities.json"


@lru_cache(maxsize=1)
def load_city_catalog() -> tuple[dict, ...]:
    if not CITIES_FILE.exists():
        return (
            {"province": "北京", "city": "北京", "adcode": "110000"},
            {"province": "四川", "city": "成都", "adcode": "510100"},
        )
    payload = json.loads(CITIES_FILE.read_text(encoding="utf-8"))
    return tuple(payload.get("cities") or [])


@lru_cache(maxsize=1)
def city_file_map() -> dict[str, str]:
    """城市名 -> POI 文件名（adcode.json）。"""
    return {entry["city"]: f"{entry['adcode']}.json" for entry in load_city_catalog()}


@lru_cache(maxsize=1)
def city_adcode_map() -> dict[str, str]:
    return {entry["city"]: entry["adcode"] for entry in load_city_catalog()}


@lru_cache(maxsize=1)
def city_coord_map() -> dict[str, tuple[float, float]]:
    """城市名 -> (lat, lon)；来自高德行政区划中心点，用于天气/城际路费估算。"""
    coords: dict[str, tuple[float, float]] = {}
    for entry in load_city_catalog():
        lat, lon = entry.get("lat"), entry.get("lon")
        if lat is None or lon is None:
            continue
        try:
            coords[entry["city"]] = (float(lat), float(lon))
        except (TypeError, ValueError):
            continue
    return coords


def city_names() -> list[str]:
    return [entry["city"] for entry in load_city_catalog()]


def adcode_to_city() -> dict[str, str]:
    return {entry["adcode"]: entry["city"] for entry in load_city_catalog()}


_ADMIN_SUFFIXES = (
    "特别行政区",
    "维吾尔自治区",
    "壮族自治区",
    "回族自治区",
    "自治区",
    "省",
    "市",
)


@lru_cache(maxsize=1)
def province_cities_map() -> dict[str, list[dict]]:
    """省份名 -> 该省城市列表（优先本地数据就绪城市，同级按 adcode 升序使省会排前）。"""
    grouped: dict[str, list[dict]] = {}
    for entry in load_city_catalog():
        prov = str(entry.get("province") or "").strip()
        if prov:
            grouped.setdefault(prov, []).append(entry)
    for prov, entries in grouped.items():
        entries.sort(key=lambda item: (0 if item.get("local") else 1, str(item.get("adcode") or ""), str(item.get("city") or "")))
    return grouped


def _strip_admin_suffix(name: str) -> str:
    cleaned = name.strip()
    for suffix in _ADMIN_SUFFIXES:
        if len(cleaned) > len(suffix) and cleaned.endswith(suffix):
            return cleaned[: -len(suffix)]
    return cleaned


def resolve_destination(raw_city: str) -> dict:
    """识别输入目的地是有效城市、省级行政区（需细化到城市）还是未知地名。

    - 直辖市/特区（北京/上海/天津/重庆/香港/澳门/台湾）直接归为有效城市；
    - 带“市”等常见行政后缀的城市名（如“北京市”“成都市”）自动规范化为目录标准名；
    - 非直辖市省级名称（如“青海”“云南省”“新疆维吾尔自治区”）返回 recommended cities 引导细化。
    """
    raw = str(raw_city or "").strip()
    if not raw:
        return {"kind": "unknown", "city": ""}

    cities = city_adcode_map()
    if raw in cities:
        return {"kind": "city", "city": raw}

    normalized = _strip_admin_suffix(raw)
    if normalized in cities:
        return {"kind": "city", "city": normalized}

    provinces = province_cities_map()
    if normalized in provinces:
        entries = provinces[normalized]
        # 单城省份（如直辖市/特区）若已包含同名城直接放行；多城普通省份拦截并推荐热门/本地城
        suggested = [str(item["city"]) for item in entries[:4]]
        return {
            "kind": "province",
            "province": normalized,
            "suggested_cities": suggested,
        }

    return {"kind": "unknown", "city": raw}
