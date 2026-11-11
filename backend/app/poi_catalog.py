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
