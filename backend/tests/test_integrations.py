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


def test_mcp_travel_server_stdio_tools_list() -> None:
    live_cmd = [PYTHON, "-m", "app.integrations.mcp_travel_server"]
    with MCPClient(live_cmd, timeout=15) as client:
        tools = client.list_tools()
    names = {tool["name"] for tool in tools}
    assert names >= {
        "query_railway_tickets",
        "travel_cost",
        "query_local_transit",
        "search_hotels",
        "query_spot_tickets",
    }


def test_mcp_travel_server_handlers_with_mocked_amap(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.integrations import mcp_travel_server as srv

    monkeypatch.setenv("AMAP_API_KEY", "test_key")

    def fake_http_get(url: str, params: dict, timeout: float = 6.0) -> dict:
        if "transit/integrated" in url and params.get("city1") != params.get("city2"):
            return {
                "status": "1",
                "route": {
                    "transits": [
                        {
                            "cost": {"transit_fee": "653.0", "duration": "18360"},
                            "segments": [
                                {
                                    "railway": {
                                        "trip": "G28",
                                        "name": "G28",
                                        "type": "G字头的高铁火车",
                                        "distance": "1318000",
                                        "time": "18360",
                                        "departure_stop": {"name": "上海虹桥", "time": "1755"},
                                        "arrival_stop": {"name": "北京南", "time": "2301"},
                                        "spaces": [
                                            {"code": "商务座", "cost": "2318.0"},
                                            {"code": "二等座", "cost": "662.0"},
                                        ],
                                    }
                                }
                            ],
                        }
                    ]
                },
            }
        if "transit/integrated" in url and params.get("city1") == params.get("city2"):
            return {
                "status": "1",
                "route": {
                    "cost": {"taxi_fee": "48.0"},
                    "transits": [
                        {
                            "walking_distance": "620",
                            "cost": {"transit_fee": "5.0", "duration": "3420"},
                            "segments": [
                                {
                                    "bus": {
                                        "buslines": [
                                            {
                                                "name": "地铁1号线八通线(环球度假区--古城)",
                                                "type": "地铁线路",
                                                "departure_stop": {"name": "天安门东"},
                                                "arrival_stop": {"name": "西单"},
                                            }
                                        ]
                                    }
                                },
                                {
                                    "bus": {
                                        "buslines": [
                                            {
                                                "name": "地铁4号线大兴线(天宫院--安河桥北)",
                                                "type": "地铁线路",
                                                "departure_stop": {"name": "西单"},
                                                "arrival_stop": {"name": "北宫门"},
                                            }
                                        ]
                                    }
                                },
                            ],
                        }
                    ],
                },
            }
        if "place/text" in url and params.get("types") == "100100":
            return {
                "status": "1",
                "pois": [
                    {
                        "name": "北京测试全季酒店",
                        "address": "东城区王府井大街1号",
                        "business": {"rating": "4.8", "cost": "488.0", "tel": "010-12345678"},
                        "photos": [{"url": "https://example.com/h.jpg"}],
                    }
                ],
            }
        if "place/text" in url:
            return {
                "status": "1",
                "pois": [
                    {
                        "name": params.get("keywords", ""),
                        "business": {"cost": "60.0", "opentime_today": "08:30-17:00"},
                    }
                ],
            }
        return {"status": "0"}

    monkeypatch.setattr(srv, "_http_get", fake_http_get)

    rail = srv.query_railway_tickets({"origin": "上海", "destination": "北京", "travelers": 2})
    assert rail["source"] == "mcp:amap_railway"
    assert rail["recommended_train"]["trip"] == "G28"
    assert rail["recommended_train"]["departure_time"] == "17:55"
    assert rail["one_way_cny"] == 662.0
    assert rail["cost"] == round(662.0 * 2 * 2)

    transit = srv.query_local_transit(
        {
            "city": "北京",
            "origin_lat": 39.9163,
            "origin_lon": 116.3972,
            "dest_lat": 39.9999,
            "dest_lon": 116.2755,
            "origin_name": "故宫博物院",
            "dest_name": "颐和园",
        }
    )
    assert transit["ok"] is True
    assert transit["source"] == "mcp:amap_transit"
    assert transit["fare_cny"] == 5.0
    assert transit["taxi_fee_cny"] == 48.0
    assert len(transit["lines"]) == 2
    assert "地铁1号线八通线" in transit["lines"][0]

    hotel = srv.search_hotels({"city": "北京", "nights": 2, "level": "舒适型", "guests": 2})
    assert hotel["source"] == "mcp:amap_hotel_live"
    assert hotel["has_realtime_price"] is True
    assert hotel["price_per_night"] == 488
    assert hotel["total"] == 976

    tickets = srv.query_spot_tickets({"city": "北京", "spot_names": ["故宫博物院"]})
    assert tickets["live_hits"] == 1
    assert tickets["tickets"][0]["ticket_cny"] == 60.0
    assert tickets["tickets"][0]["price_source"] == "amap_business_cost"


def test_12306_station_and_ticket_text_parsing() -> None:
    from_code, to_code = providers._parse_12306_station_codes(
        {"上海": {"station_code": "SHH"}, "北京": {"station_code": "BJP"}},
        "上海",
        "北京",
    )
    assert (from_code, to_code) == ("SHH", "BJP")

    sample_text = (
        "G28 上海虹桥(17:55) -> 北京南(23:01) 历时5小时06分\n"
        "商务座:有 2318元 | 一等座:有 1060元 | 二等座:有 662元\n"
        "Z282 上海(19:10) -> 北京(09:20) 历时14小时10分\n"
        "硬卧:有 312.5元 | 硬座:有 177.5元\n"
    )
    parsed = providers._parse_12306_tickets({"text": sample_text}, "上海", "北京", travelers=2)
    assert parsed is not None
    assert parsed["source"] == "mcp_12306"
    assert parsed["recommended_train"]["trip"] == "G28"
    assert parsed["one_way_cny"] == 662.0
    assert parsed["cost"] == 662 * 2 * 2
    assert len(parsed["trains"]) == 2


def test_cost_model_integrates_live_rail_transit_and_tickets(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.utils.cost_model import estimate_cost

    monkeypatch.setattr(
        providers,
        "get_travel_cost",
        lambda req: {
            "cost": 2648,
            "one_way_cny": 662.0,
            "mode": "高铁",
            "one_way_km": 1318.0,
            "travelers": 2,
            "recommended_train": {
                "trip": "G28",
                "departure_station": "上海虹桥",
                "departure_time": "17:55",
                "arrival_station": "北京南",
                "arrival_time": "23:01",
                "duration_min": 306,
                "one_way_cny": 662.0,
            },
            "trains": [{"trip": "G28", "one_way_cny": 662.0}],
            "source": "mcp:amap_railway",
            "source_label": "MCP 实时铁路车次",
            "note": "G28 单程 ¥662",
            "reference": {},
        },
    )
    monkeypatch.setattr(
        providers,
        "get_local_transit",
        lambda city, a, b: {
            "ok": True,
            "mode": "地铁",
            "lines": ["地铁1号线(天安门东→西单)", "地铁4号线(西单→北宫门)"],
            "duration_min": 57,
            "walking_m": 620,
            "distance_km": 14.0,
            "fare_cny": 5.0,
            "taxi_fee_cny": 48.0,
            "summary": "地铁1号线 → 地铁4号线 · 约57分钟 · ¥5",
            "source": "mcp:amap_transit",
            "source_label": "MCP 高德实时公交/地铁",
        },
    )
    monkeypatch.setattr(
        providers,
        "get_spot_tickets",
        lambda city, names: {
            "city": city,
            "tickets": [{"name": "故宫博物院", "ticket_cny": 60.0, "price_source": "mcp_ticket"}],
            "verified_prices": {"故宫博物院": 60.0},
            "live_hits": 1,
            "source": "mcp_ticket",
            "source_label": "MCP 实时门票",
            "note": "外部门票 MCP",
        },
    )

    itinerary = {
        "city": "北京",
        "days": [
            {
                "day": 1,
                "spots": [
                    {"poi_id": "p1", "name": "故宫博物院", "lat": 39.9163, "lon": 116.3972, "ticket_cny": 40},
                    {"poi_id": "p2", "name": "颐和园", "lat": 39.9999, "lon": 116.2755, "ticket_cny": 30},
                ],
            }
        ],
    }
    req = {"city": "北京", "origin_city": "上海", "days": 1, "travelers": 2, "hotel_level": "舒适型", "budget_cny": 5000}
    bd = estimate_cost(req, itinerary)
    assert bd["intercity_recommended_train"]["trip"] == "G28"
    assert bd["local_transport_source"] == "mcp:amap_transit"
    assert len(bd["local_transit_legs"]) == 1
    assert bd["local_transport"] == round((5.0 + 6.0) * 2)
    assert bd["ticket_source"] == "mcp_ticket"
    assert bd["tickets_per_person"] == 90  # 60 (MCP override) + 30
    assert bd["tickets"] == 180  # 90 × 2 travelers
    assert bd["total"] == bd["tickets"] + bd["hotel"] + bd["meals"] + bd["local_transport"] + bd["intercity_transport"]


def test_configured_agent_mcp_servers_live_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.integrations.mcp_pool import configured_agent_mcp_servers

    monkeypatch.setenv("AGENT_MCP_SERVERS", "")
    monkeypatch.setenv("AGENT_ENABLE_DEMO_MCP", "0")
    monkeypatch.setenv("AGENT_ENABLE_LIVE_MCP", "1")
    monkeypatch.setenv("RAILWAY_MCP_CMD", "npx -y 12306-mcp")
    servers = configured_agent_mcp_servers()
    assert "travel_live" in servers
    assert "railway" in servers
    assert servers["railway"] == ["npx", "-y", "12306-mcp"]
