"""交通时间工具（离线矩阵优先，缺省 haversine）。"""
from __future__ import annotations

from functools import lru_cache

from app.services.travel_service import TravelService
from app.tools.base import ToolResult
from app.utils.time_grid import haversine_km, travel_minutes


@lru_cache(maxsize=1)
def _travel_service() -> TravelService:
    return TravelService()


def minutes_between(from_poi: dict, to_poi: dict) -> tuple[int, str]:
    """返回 (分钟, 来源 matrix|haversine)。"""
    service = _travel_service()
    return service.lookup(from_poi["id"], to_poi["id"])


async def travel_time(from_poi: dict, to_poi: dict) -> ToolResult:
    minutes, source = minutes_between(from_poi, to_poi)
    distance = haversine_km(from_poi["lat"], from_poi["lon"], to_poi["lat"], to_poi["lon"])
    return ToolResult(ok=True, data={"distance_km": round(distance, 2), "minutes": minutes, "source": source})


def travel_matrix(pois: list[dict]) -> dict[str, int]:
    """候选 POI 两两交通时间（分钟），键为 'id1->id2'。"""
    matrix: dict[str, int] = {}
    for source in pois:
        for target in pois:
            if source["id"] == target["id"]:
                continue
            minutes, _ = minutes_between(source, target)
            matrix[f"{source['id']}->{target['id']}"] = minutes
    return matrix
