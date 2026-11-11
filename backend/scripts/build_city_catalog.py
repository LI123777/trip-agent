# -*- coding: utf-8 -*-
"""构建全国城市目录（地级市级别）：cities.json（全部）+ cities_local.json（已有本地数据的 58 城）。

数据源：高德行政区划 API（一次请求返回省 + 地级市/直辖市）。
- 直辖市：使用省级 adcode（北京 110000 等）；
- 港澳：作为单个城市（香港 810000 / 澳门 820000）；
- 台湾：作为单个城市（台湾 710000），POI 数据按需在线拉取；
- 其余省份：取 level=city 的地级行政区（含省直辖县级市）。

用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/build_city_catalog.py
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
BACKEND = PROJECT / "backend"
DATA_DIR = BACKEND / "data"
CITIES_FILE = DATA_DIR / "cities.json"
LOCAL_FILE = DATA_DIR / "cities_local.json"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from dotenv import load_dotenv  # noqa: E402

load_dotenv(PROJECT / ".env", override=True)

import requests  # noqa: E402

API_URL = "https://restapi.amap.com/v3/config/district"
KEY = os.getenv("AMAP_API_KEY", "")

MUNICIPALITIES = {"北京市": "北京", "上海市": "上海", "天津市": "天津", "重庆市": "重庆"}
SPECIAL_REGIONS = {"香港特别行政区": "香港", "澳门特别行政区": "澳门"}
PROVINCE_ALIASES = {
    "内蒙古自治区": "内蒙古",
    "广西壮族自治区": "广西",
    "西藏自治区": "西藏",
    "宁夏回族自治区": "宁夏",
    "新疆维吾尔自治区": "新疆",
    "台湾省": "台湾",
    "香港特别行政区": "香港",
    "澳门特别行政区": "澳门",
}


def normalize_province(name: str) -> str:
    if name in PROVINCE_ALIASES:
        return PROVINCE_ALIASES[name]
    for suffix in ("省", "市"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def normalize_city(name: str) -> str:
    return name[:-1] if name.endswith("市") else name


def load_local_cities() -> list[dict]:
    if LOCAL_FILE.exists():
        payload = json.loads(LOCAL_FILE.read_text(encoding="utf-8"))
        return list(payload.get("cities") or [])
    if CITIES_FILE.exists():
        payload = json.loads(CITIES_FILE.read_text(encoding="utf-8"))
        return [item for item in (payload.get("cities") or []) if item.get("local", True)]
    return []


def fetch_districts() -> list[dict]:
    params = {"key": KEY, "keywords": "中国", "subdistrict": 2, "extensions": "base"}
    response = requests.get(API_URL, params=params, timeout=30)
    payload = response.json()
    if payload.get("status") != "1":
        raise SystemExit(f"高德行政区划接口失败: {payload.get('info')}")
    top = (payload.get("districts") or [{}])[0]
    return top.get("districts") or []


def parse_center(value: str | None) -> tuple[float, float] | None:
    """高德中心点格式 'lon,lat' -> (lat, lon)。"""
    if not value or "," not in str(value):
        return None
    try:
        lon_text, lat_text = str(value).split(",", 1)
        return float(lat_text), float(lon_text)
    except ValueError:
        return None


def build() -> tuple[list[dict], list[dict]]:
    local_cities = load_local_cities()
    local_adcodes = {item["adcode"] for item in local_cities}
    local_by_adcode = {item["adcode"]: item for item in local_cities}

    cities: list[dict] = []
    provinces = fetch_districts()
    for province in provinces:
        province_name = province.get("name", "")
        province_adcode = str(province.get("adcode") or "")
        display_province = normalize_province(province_name)
        province_center = parse_center(province.get("center"))
        if province_name in MUNICIPALITIES:
            city = MUNICIPALITIES[province_name]
            adcode = province_adcode
            item = {"province": display_province, "city": city, "adcode": adcode,
                    "local": adcode in local_adcodes}
            if province_center:
                item["lat"], item["lon"] = province_center
            cities.append(item)
            continue
        if province_name in SPECIAL_REGIONS:
            city = SPECIAL_REGIONS[province_name]
            item = {"province": display_province, "city": city, "adcode": province_adcode,
                    "local": province_adcode in local_adcodes}
            if province_center:
                item["lat"], item["lon"] = province_center
            cities.append(item)
            continue
        if province_name == "台湾省":
            item = {"province": "台湾", "city": "台湾", "adcode": "710000", "local": False}
            if province_center:
                item["lat"], item["lon"] = province_center
            cities.append(item)
            continue
        for district in province.get("districts") or []:
            if str(district.get("level")) != "city":
                continue
            adcode = str(district.get("adcode") or "")
            city_name = normalize_city(district.get("name", ""))
            if not adcode or not city_name:
                continue
            local = adcode in local_adcodes
            item = {"province": display_province, "city": city_name, "adcode": adcode, "local": local}
            center = parse_center(district.get("center")) or province_center
            if center:
                item["lat"], item["lon"] = center
            if local and adcode in local_by_adcode:
                item["city"] = local_by_adcode[adcode]["city"]
                item["province"] = local_by_adcode[adcode]["province"]
            cities.append(item)

    # 补回本地城市（防止行政区划接口缺失/重名）
    existing = {(item["province"], item["city"]) for item in cities}
    for item in local_cities:
        if (item["province"], item["city"]) not in existing:
            cities.append({**item, "local": True})

    cities.sort(key=lambda item: (item["province"], item["city"]))
    return cities, local_cities


def main() -> int:
    if not KEY:
        print("AMAP_API_KEY 未配置")
        return 1
    cities, local_cities = build()
    payload = {
        "note": "全国地级市目录（高德行政区划）；local=true 表示已有本地 POI/酒店/攻略数据",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cities": cities,
    }
    CITIES_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    LOCAL_FILE.write_text(
        json.dumps({"note": "已有本地数据的 58 城（POI/酒店/交通矩阵）", "cities": local_cities}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    local_count = sum(1 for item in cities if item.get("local"))
    print(f"全国城市: {len(cities)}（local={local_count}）")
    print(f"写入 {CITIES_FILE}")
    print(f"写入 {LOCAL_FILE}（{len(local_cities)} 城）")
    provinces = sorted({item["province"] for item in cities})
    print(f"省级区域: {len(provinces)} -> {provinces}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

