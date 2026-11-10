"""交通服务：矩阵优先（按城市懒加载），缺省回退 haversine。"""
from __future__ import annotations

import json

from app.config import DATA_DIR
from app.poi_catalog import city_adcode_map
from app.utils.time_grid import haversine_km, travel_minutes

MATRICES_DIR = DATA_DIR / "matrices"


class TravelService:
    def __init__(self) -> None:
        self.pois: dict[str, dict] = {}
        self.poi_city: dict[str, str] = {}
        self._matrices: dict[str, dict[str, int]] = {}
        self._load_pois()

    def _load_pois(self) -> None:
        poi_dir = DATA_DIR / "poi"
        if not poi_dir.exists():
            return
        for path in poi_dir.glob("*.json"):
            if path.name.startswith("_"):
                continue
            try:
                pois = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for poi in pois:
                if not isinstance(poi, dict) or "id" not in poi:
                    continue
                self.pois[poi["id"]] = poi
                city = poi.get("city")
                if city:
                    self.poi_city[poi["id"]] = city

    def _matrix_for(self, city: str) -> dict[str, int]:
        if city in self._matrices:
            return self._matrices[city]
        matrix: dict[str, int] = {}
        adcode = city_adcode_map().get(city)
        path = MATRICES_DIR / f"{adcode}.json" if adcode else None
        if path and path.exists():
            try:
                matrix = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                matrix = {}
        self._matrices[city] = matrix
        return matrix

    def lookup(self, from_id: str, to_id: str) -> tuple[int, str]:
        """返回 (分钟, 来源 matrix|haversine)。"""
        key = f"{from_id}->{to_id}"
        city = self.poi_city.get(from_id)
        if city:
            matrix = self._matrix_for(city)
            if key in matrix:
                return int(matrix[key]), "matrix"
        source = self.pois.get(from_id)
        target = self.pois.get(to_id)
        if source and target:
            distance = haversine_km(source["lat"], source["lon"], target["lat"], target["lon"])
            return travel_minutes(distance), "haversine"
        return 0, "haversine"

    def minutes(self, from_id: str, to_id: str) -> int:
        return self.lookup(from_id, to_id)[0]


def get_travel_service() -> TravelService:
    return TravelService()
