"""天气城市坐标测试（离线，不调用 QWeather）。"""
from __future__ import annotations

from app.poi_catalog import city_coord_map
from app.tools.weather import _city_coords


def test_city_coord_map_covers_nationwide() -> None:
    coords = city_coord_map()
    assert len(coords) >= 360
    for city in ("北京", "西安", "杭州", "洛阳", "开封", "香港", "台湾", "拉萨"):
        assert city in coords
        lat, lon = coords[city]
        assert 15 < lat < 55
        assert 70 < lon < 140


def test_weather_city_coords_resolution() -> None:
    assert _city_coords("北京") is not None
    assert _city_coords("西安") is not None
    assert _city_coords("不存在城市") is None
