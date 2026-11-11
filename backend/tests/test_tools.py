import asyncio

import pytest

from app.tools.base import ToolResult, error
from app.tools.poi_search import load_city_pois, poi_search, select_candidates
from app.tools.travel_time import minutes_between, travel_matrix


def test_error_tool_result() -> None:
    result = error("timeout", "x")
    assert result.ok is False
    assert result.error["type"] == "timeout"


def test_invalid_error_type_rejected() -> None:
    with pytest.raises(AssertionError):
        error("not_a_type")


def test_poi_data_has_required_fields() -> None:
    for city in ("北京", "成都"):
        pois = load_city_pois(city)
        assert len(pois) >= 30
        required = {"id", "name", "city", "lat", "lon", "category", "open", "close", "duration_min", "ticket_cny"}
        for poi in pois:
            assert required <= set(poi), (city, poi.get("id"))
            assert 70 < poi["lon"] < 140 and 15 < poi["lat"] < 55


def test_select_candidates_respects_interest() -> None:
    pois = load_city_pois("北京")
    ranked = select_candidates(pois, {"interests": ["历史"]}, limit=10)
    assert len(ranked) == 10
    # 第一位应当命中「历史」标签
    assert "历史" in (ranked[0].get("tags") or [])


def test_travel_matrix_shape() -> None:
    pois = load_city_pois("北京")[:3]
    matrix = travel_matrix(pois)
    assert len(matrix) == 3 * 2
    assert all(isinstance(value, int) and value >= 0 for value in matrix.values())


def test_travel_time_lookup() -> None:
    pois = load_city_pois("北京")
    minutes, source = minutes_between(pois[0], pois[1])
    assert minutes >= 0
    assert source in ("matrix", "haversine")


def test_poi_search_unknown_city() -> None:
    result = asyncio.run(poi_search("不存在的城市"))
    assert result.ok is False
    assert result.error["type"] == "not_found"


def test_build_messages_g1_contains_tool_context() -> None:
    from app.eval.runner import build_messages

    pois = load_city_pois("北京")
    request = {"city": "北京", "days": 2, "interests": ["历史"]}
    _, user = build_messages("g1", request, pois, {"candidates": [], "travel": {"a->b": 5}})
    assert "交通时间" in user
    assert "候选 POI" in user


def test_tool_result_to_dict() -> None:
    result = ToolResult(ok=True, data={"x": 1})
    assert result.to_dict()["data"] == {"x": 1}

def test_city_catalog_covers_nationwide() -> None:
    from app.poi_catalog import load_city_catalog
    cities = load_city_catalog()
    assert len(cities) >= 300
    names = {item["city"] for item in cities}
    assert {"北京", "上海", "广州", "洛阳", "桂林"} <= names
    local_count = sum(1 for item in cities if item.get("local"))
    assert local_count == 58


def test_non_local_city_pois_offline_returns_empty() -> None:
    from app.tools.poi_search import load_city_pois
    assert load_city_pois("开封") == []

