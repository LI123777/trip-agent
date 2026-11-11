"""集成层测试：MCP 协议、provider 降级、携程解析。"""
from __future__ import annotations

import json
import sys

import pytest

from app.integrations import providers
from app.integrations.mcp_client import MCPClient

PYTHON = sys.executable
DEMO_CMD = [PYTHON, "-m", "app.integrations.mcp_demo_server"]


def test_mcp_demo_server_travel_cost() -> None:
    with MCPClient(DEMO_CMD, timeout=15) as client:
        tools = client.list_tools()
        assert {tool["name"] for tool in tools} >= {"travel_cost", "search_hotels"}
        result = client.call_tool("travel_cost", {"origin": "上海", "destination": "北京", "travelers": 2})
    assert result["source"].startswith("mcp")
    assert result["cost"] > 0
    assert result["mode"] in ("高铁", "高铁/飞机", "飞机")


def test_mcp_demo_server_hotels() -> None:
    with MCPClient(DEMO_CMD, timeout=15) as client:
        result = client.call_tool("search_hotels", {"city": "北京", "nights": 2, "level": "舒适型", "guests": 2})
    assert result["source"].startswith("mcp")
    assert result["total"] > 0
    assert len(result["hotels"]) == 3


def test_provider_estimate_mode_offline() -> None:
    providers.clear_cache()
    request = {"city": "北京", "origin_city": "上海", "travelers": 2, "days": 3,
               "hotel_level": "舒适型", "dates": None}
    travel = providers.get_travel_cost(request)
    hotel = providers.get_hotel_price(request)
    assert travel["source"] == "estimate"
    assert hotel["source"] in ("estimate", "amap_hotels")
    assert travel["cost"] > 0
    assert hotel["total"] > 0


def test_provider_amap_route_mocked(monkeypatch: pytest.MonkeyPatch) -> None:
    providers.clear_cache()
    monkeypatch.setattr(providers, "_realtime_enabled", lambda: True)
    monkeypatch.setattr(providers, "_amap_route", lambda request: {
        "cost": 900, "mode": "高铁", "one_way_km": 1200.0, "travelers": 2,
        "source": "amap_route", "source_label": "高德实时路径+估算",
        "note": "mocked route", "reference": {"road_distance_km": 1200.0, "road_tolls_cny": 500},
    })
    result = providers.get_travel_cost({"city": "北京", "origin_city": "上海", "travelers": 2})
    assert result["source"] == "amap_route"
    assert result["cost"] == 900


def test_ctrip_price_extraction() -> None:
    payload = {"data": {"hotels": [
        {"hotelName": "A 酒店", "price": "399"},
        {"hotelName": "B 酒店", "minPrice": 288.5},
        {"hotelName": "C 酒店", "price": "¥1,280"},
    ]}}
    prices = providers._extract_prices(payload)
    assert {item["price_per_night"] for item in prices} >= {399, 288, 1280}


def test_ctrip_provider_mocked(monkeypatch: pytest.MonkeyPatch) -> None:
    providers.clear_cache()
    monkeypatch.setattr(providers, "_realtime_enabled", lambda: True)
    monkeypatch.setattr(providers, "_ctrip_hotel", lambda request: {
        "level": "舒适型", "nights": 2, "rooms": 1, "price_per_night": 450, "total": 900,
        "hotels": [{"name": "携程酒店", "price_per_night": 450}],
        "source": "ctrip_api", "source_label": "携程 API", "note": "mocked",
    })
    result = providers.get_hotel_price({"city": "北京", "days": 3, "hotel_level": "舒适型",
                                        "travelers": 1, "dates": None})
    assert result["source"] == "ctrip_api"
    assert result["total"] == 900


def test_provider_status() -> None:
    status = providers.provider_status()
    assert "realtime" in status
    assert "ctrip_hotel_api" in status
    assert "travel_mcp" in status


def test_mcp_messages_are_valid_json() -> None:
    with MCPClient(DEMO_CMD, timeout=15) as client:
        response = client._request("tools/list", {})
    assert response is not None
    json.dumps(response)  # 可序列化
    assert isinstance(response.get("tools"), list)
