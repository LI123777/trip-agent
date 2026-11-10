# -*- coding: utf-8 -*-
"""内置 MCP demo server（stdio）：旅行费用 + 酒店价格工具。

用途：
- 让项目在**没有携程/12306 凭证**时也能走通 MCP 链路（返回估算值并标注 source）；
- 作为外部真实 MCP server 的接口样板：工具名/参数/返回结构一致即可替换。

工具：
- travel_cost(origin, destination, travelers=1, date=None) -> {cost, mode, distance_km, source,...}
- search_hotels(city, nights=1, level="舒适型", guests=2) -> {hotels:[...], total, source,...}

启动（由 MCPClient 以子进程方式拉起）：
    python -m app.integrations.mcp_demo_server
注意：stdout 只输出 JSON-RPC，日志走 stderr。
"""
from __future__ import annotations

import json
import math
import sys

from app.integrations.mcp_client import MCPError
from app.utils.cost_model import (
    HOTEL_BASE_PER_NIGHT,
    city_center,
    city_factor,
    clamp_hotel_level,
)
from app.utils.time_grid import haversine_km

PROTOCOL_VERSION = "2024-11-05"


def _tier_estimate(distance_km: float) -> dict:
    if distance_km <= 700:
        mode, rate, minimum = "高铁", 0.45, 60.0
    elif distance_km <= 1600:
        mode, rate, minimum = "高铁/飞机", 0.50, 250.0
    else:
        mode, rate, minimum = "飞机", 0.55, 450.0
    one_way = max(minimum, rate * distance_km)
    return {"mode": mode, "one_way": round(one_way)}


def travel_cost(arguments: dict) -> dict:
    origin = str(arguments.get("origin") or "").strip()
    destination = str(arguments.get("destination") or "").strip()
    travelers = max(int(arguments.get("travelers") or 1), 1)
    if not origin or not destination or origin == destination:
        return {"cost": 0, "mode": "未计算", "distance_km": None, "travelers": travelers,
                "source": "mcp:demo_estimate", "note": "未填出发地或同城"}
    center_a, center_b = city_center(origin), city_center(destination)
    if center_a is None or center_b is None:
        return {"cost": 0, "mode": "未计算", "distance_km": None, "travelers": travelers,
                "source": "mcp:demo_estimate", "note": "缺少城市坐标，无法估算"}
    distance = haversine_km(center_a[0], center_a[1], center_b[0], center_b[1])
    tier = _tier_estimate(distance)
    total = round(tier["one_way"] * 2 * travelers)
    return {
        "cost": total,
        "mode": tier["mode"],
        "distance_km": round(distance, 1),
        "travelers": travelers,
        "one_way_cny": tier["one_way"],
        "note": f"{origin}→{destination} 直线约 {distance:.0f}km，{tier['mode']}估算往返 ×{travelers} 人",
        "source": "mcp:demo_estimate",
    }


def search_hotels(arguments: dict) -> dict:
    city = str(arguments.get("city") or "").strip()
    nights = max(int(arguments.get("nights") or 1), 0)
    level = clamp_hotel_level(arguments.get("level"))
    guests = max(int(arguments.get("guests") or 2), 1)
    rooms = math.ceil(guests / 2)
    factor = city_factor(city)
    hotels = []
    for option_level in ("经济型", "舒适型", "豪华型"):
        unit_price = round(HOTEL_BASE_PER_NIGHT[option_level] * factor)
        hotels.append(
            {
                "name": f"{option_level}酒店（MCP 估算均价）",
                "level": option_level,
                "price_per_night": unit_price,
                "rooms": rooms,
                "nights": nights,
                "total": unit_price * rooms * nights,
                "source": "mcp:demo_estimate",
            }
        )
    chosen = next(item for item in hotels if item["level"] == level)
    return {
        "city": city,
        "level": level,
        "guests": guests,
        "rooms": rooms,
        "nights": nights,
        "hotels": hotels,
        "total": chosen["total"],
        "price_per_night": chosen["price_per_night"],
        "source": "mcp:demo_estimate",
        "note": "内置 MCP demo server 估算；配置携程 API/真实 MCP 后自动切换",
    }


TOOLS = [
    {
        "name": "travel_cost",
        "description": "查询出发地到目的地的往返路费（支持火车/飞机估算）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string"},
                "destination": {"type": "string"},
                "travelers": {"type": "integer", "default": 1},
                "date": {"type": "string"},
            },
            "required": ["origin", "destination"],
        },
    },
    {
        "name": "search_hotels",
        "description": "查询目的地酒店价格（按档次返回每晚价格与总价）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "nights": {"type": "integer", "default": 1},
                "level": {"type": "string", "enum": ["经济型", "舒适型", "豪华型"]},
                "guests": {"type": "integer", "default": 2},
            },
            "required": ["city"],
        },
    },
]


def _result(request_id, result) -> None:
    print(json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}, ensure_ascii=False), flush=True)


def _error(request_id, message: str) -> None:
    print(json.dumps({"jsonrpc": "2.0", "id": request_id,
                      "error": {"code": -32603, "message": message}}, ensure_ascii=False), flush=True)


def handle(message: dict) -> None:
    method = message.get("method")
    request_id = message.get("id")
    if method == "initialize":
        _result(request_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "trip-agent-demo-mcp", "version": "0.1.0"},
        })
        return
    if method in ("notifications/initialized", "notifications/cancelled"):
        return
    if method == "tools/list":
        _result(request_id, {"tools": TOOLS})
        return
    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        try:
            if name == "travel_cost":
                payload = travel_cost(arguments)
            elif name == "search_hotels":
                payload = search_hotels(arguments)
            else:
                _error(request_id, f"unknown tool: {name}")
                return
        except Exception as exc:  # noqa: BLE001
            _error(request_id, f"{type(exc).__name__}: {exc}")
            return
        _result(request_id, {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]})
        return
    _error(request_id, f"unknown method: {method}")


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        try:
            handle(message)
        except MCPError as exc:
            print(f"[demo-mcp] {exc}", file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
