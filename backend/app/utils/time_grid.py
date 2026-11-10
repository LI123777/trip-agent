"""时间/距离工具。"""
from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0
ROAD_FACTOR = 1.35  # haversine 直线距离 -> 道路距离的保守系数
CITY_SPEED_KMH = 25.0  # 市内平均速度（含步行/等车）


def to_min(hhmm: str) -> int:
    hour, minute = hhmm.split(":")
    return int(hour) * 60 + int(minute)


def from_min(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def travel_minutes(dist_km: float, speed_kmh: float = CITY_SPEED_KMH) -> int:
    return max(1, round((dist_km * ROAD_FACTOR) / speed_kmh * 60))
