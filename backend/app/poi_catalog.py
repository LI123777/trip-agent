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


def city_names() -> list[str]:
    return [entry["city"] for entry in load_city_catalog()]


def adcode_to_city() -> dict[str, str]:
    return {entry["adcode"]: entry["city"] for entry in load_city_catalog()}
