"""POI 数据服务：加载/校验/白名单。"""
from __future__ import annotations

from app.tools.poi_search import load_city_pois


class PoiService:
    def load(self, city: str) -> dict[str, dict]:
        return {poi["id"]: poi for poi in load_city_pois(city)}

    def candidates(self, city: str) -> list[dict]:
        return load_city_pois(city)


def get_poi_service() -> PoiService:
    return PoiService()
