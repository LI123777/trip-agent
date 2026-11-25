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


def test_mcp_pool_reuses_pid_and_reconnects_after_crash() -> None:
    from app.integrations.mcp_pool import MCPConnectionPool

    pool = MCPConnectionPool(failure_threshold=3, recovery_timeout_sec=30.0)
    try:
        r1 = pool.call_tool(DEMO_CMD, "travel_cost", {"origin": "上海", "destination": "北京", "travelers": 1}, server_name="demo", timeout=15)
        pid1 = pool.status()["servers"][0]["pid"]
        r2 = pool.call_tool(DEMO_CMD, "travel_cost", {"origin": "杭州", "destination": "北京", "travelers": 2}, server_name="demo", timeout=15)
        pid2 = pool.status()["servers"][0]["pid"]
        assert r1["cost"] > 0 and r2["cost"] > 0
        assert pid1 is not None and pid1 == pid2  # 复用同一长连接子进程

        # 模拟子进程意外退出 -> 连接池应自动重连并成功返回
        slot = next(iter(pool._slots.values()))
        assert slot.client is not None
        slot.client.close()
        r3 = pool.call_tool(DEMO_CMD, "travel_cost", {"origin": "上海", "destination": "北京", "travelers": 1}, server_name="demo", timeout=15)
        pid3 = pool.status()["servers"][0]["pid"]
        assert r3["cost"] > 0
        assert pid3 is not None and pid3 != pid1
    finally:
        pool.close_all()


def test_mcp_pool_circuit_breaker_opens_on_repeated_failures() -> None:
    from app.integrations.mcp_client import MCPError
    from app.integrations.mcp_pool import MCPConnectionPool

    pool = MCPConnectionPool(failure_threshold=2, recovery_timeout_sec=60.0)
    bad_cmd = [PYTHON, "-c", "import sys; sys.exit(1)"]
    try:
        for _ in range(2):
            with pytest.raises(MCPError):
                pool.call_tool(bad_cmd, "travel_cost", {}, server_name="broken", timeout=3)
        status = pool.status()["servers"][0]
        assert status["circuit_state"] == "open"
        with pytest.raises(MCPError, match="circuit breaker is open"):
            pool.call_tool(bad_cmd, "travel_cost", {}, server_name="broken", timeout=3)
    finally:
        pool.close_all()


def test_mcp_dynamic_discovery_mounts_into_tool_agent() -> None:
    import asyncio
    from app.integrations.mcp_pool import MCPConnectionPool
    from app.orchestrator.tool_agent import run_tool_agent
    from app.tools.poi_search import load_city_pois

    pois = load_city_pois("北京")
    pool = MCPConnectionPool()
    seen_tools: list[str] = []
    mcp_obs: list[dict] = []

    responses = [
        {
            "content": "",
            "tool_calls": [
                {"id": "m1", "name": "mcp__demo__travel_cost", "arguments": json.dumps({"origin": "上海", "destination": "北京", "travelers": 2})},
                {"id": "m2", "name": "optimize_schedule", "arguments": json.dumps({"earliest_start": "09:30"})},
            ],
            "prompt_tokens": 10,
            "completion_tokens": 10,
            "latency_ms": 1,
        },
        {
            "content": "",
            "tool_calls": [{"id": "m3", "name": "submit_itinerary", "arguments": json.dumps({"use_solved": True})}],
            "prompt_tokens": 10,
            "completion_tokens": 10,
            "latency_ms": 1,
        },
    ]

    async def fake_chat(messages, tools):
        if not seen_tools:
            seen_tools.extend(tool["function"]["name"] for tool in tools)
        for msg in messages:
            if msg.get("role") == "tool" and msg.get("name") == "mcp__demo__travel_cost":
                mcp_obs.append(json.loads(msg["content"]))
        return responses.pop(0)

    try:
        req = {
            "city": "北京", "days": 2, "budget_cny": 6000, "origin_city": "上海",
            "interests": ["历史", "美食"], "constraints": [], "travelers": 2, "hotel_level": "舒适型",
        }
        result = asyncio.run(
            run_tool_agent(
                req,
                pois,
                mode="hybrid",
                chat_fn=fake_chat,
                mcp_servers={"demo": DEMO_CMD},
                mcp_pool_override=pool,
            )
        )
        assert result["status"] == "success", result
        assert "mcp__demo__travel_cost" in seen_tools
        assert any(step["node"] == "mcp_discover" for step in result["trace"])
        assert mcp_obs and mcp_obs[0]["ok"] is True and mcp_obs[0]["result"]["cost"] > 0
    finally:
        pool.close_all()
