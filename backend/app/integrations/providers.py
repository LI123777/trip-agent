# -*- coding: utf-8 -*-
"""费用查询 provider：携程 API / MCP / 高德路径 / 估算，按优先级自动选择并降级。

优先级：
- 酒店：携程酒店 API（配置 CTRIP_HOTEL_API_URL + CTRIP_HOTEL_API_KEY）
        → 酒店 MCP（HOTEL_MCP_CMD，工具名 HOTEL_MCP_TOOL，默认 search_hotels）
        → 本地估算（按档次/城市系数）
- 城际路费：旅行 MCP（TRAVEL_MCP_CMD，工具名 TRAVEL_MCP_TOOL，默认 travel_cost）
        → 高德驾车路径（真实距离/过路费）+ 火车/飞机估算
        → 纯距离分档估算

降级原则：任何外部查询失败/超时 3 秒内自动回退，不阻塞行程生成；结果带 source 字段便于前端展示。
缓存：进程内 TTL 30 分钟（城市/档次/人数/日期为 key），避免每次生成都打外部接口。
"""
from __future__ import annotations

import json
import math
import os
import time
from typing import Any

from app.config import settings
from app.integrations.mcp_client import MCPError
from app.integrations.mcp_pool import configured_agent_mcp_servers, mcp_pool
from app.utils.cost_model import (
    HOTEL_BASE_PER_NIGHT,
    city_center,
    city_factor,
    clamp_hotel_level,
)
from app.utils.time_grid import haversine_km

CACHE_TTL_SEC = 1800
_CACHE: dict[str, tuple[float, dict]] = {}

SOURCE_LABELS = {
    "ctrip_api": "携程 API",
    "mcp": "MCP",
    "amap_route": "高德实时路径+估算",
    "estimate": "本地估算",
}


def _realtime_enabled() -> bool:
    raw = os.getenv("COST_REALTIME", "1").lower()
    return raw not in ("0", "false", "no", "off")


def _cache_get(key: str) -> dict | None:
    item = _CACHE.get(key)
    if item is None:
        return None
    timestamp, value = item
    if time.time() - timestamp > CACHE_TTL_SEC:
        _CACHE.pop(key, None)
        return None
    return value


def _cache_set(key: str, value: dict) -> None:
    _CACHE[key] = (time.time(), value)


def clear_cache() -> None:
    _CACHE.clear()


# ---------------- 城际路费 ----------------

def _tier_estimate(distance_km: float) -> dict:
    if distance_km <= 700:
        mode, rate, minimum = "高铁", 0.45, 60.0
    elif distance_km <= 1600:
        mode, rate, minimum = "高铁/飞机", 0.50, 250.0
    else:
        mode, rate, minimum = "飞机", 0.55, 450.0
    one_way = max(minimum, rate * distance_km)
    return {"mode": mode, "one_way": round(one_way), "rate": rate, "minimum": minimum}


def _travel_args(request: dict) -> dict:
    return {
        "origin": str(request.get("origin_city") or ""),
        "destination": str(request.get("city") or ""),
        "travelers": max(int(request.get("travelers") or 1), 1),
        "date": request.get("dates"),
    }


def _normalize_mcp_travel(payload: dict, request: dict) -> dict:
    travelers = max(int(request.get("travelers") or 1), 1)
    cost = payload.get("cost") or payload.get("total") or payload.get("price")
    if cost is None:
        raise MCPError(f"travel MCP 返回缺少 cost: {payload}")
    distance = payload.get("distance_km") or payload.get("one_way_km")
    return {
        "cost": int(round(float(cost))),
        "mode": str(payload.get("mode") or "外部查询"),
        "one_way_km": round(float(distance), 1) if distance is not None else None,
        "travelers": travelers,
        "source": "mcp",
        "source_label": SOURCE_LABELS["mcp"],
        "note": str(payload.get("note") or "MCP 实时查询"),
        "reference": payload,
    }


def _http_get_json(url: str, params: dict, headers: dict, timeout: float = 5.0) -> dict:
    import requests

    response = requests.get(url, params=params, headers=headers, timeout=timeout)
    response.raise_for_status()
    return response.json()


def _amap_route(request: dict) -> dict | None:
    if not settings.amap_api_key:
        return None
    origin_center = city_center(str(request.get("origin_city") or ""))
    destination_center = city_center(str(request.get("city") or ""))
    if not origin_center or not destination_center:
        return None
    params = {
        "key": settings.amap_api_key,
        "origin": f"{origin_center[1]},{origin_center[0]}",
        "destination": f"{destination_center[1]},{destination_center[0]}",
        "show_fields": "cost",
        "strategy": 0,
    }
    try:
        payload = _http_get_json("https://restapi.amap.com/v5/direction/driving", params, {}, timeout=5.0)
    except Exception:  # noqa: BLE001
        return None
    if payload.get("status") != "1":
        return None
    paths = (payload.get("route") or {}).get("paths") or []
    if not paths:
        return None
    path = paths[0]
    cost_info = path.get("cost") if isinstance(path.get("cost"), dict) else {}
    road_km = round(float(path.get("distance") or 0) / 1000, 1)
    tolls = int(float(cost_info.get("tolls") or 0))
    duration_min = round(float(cost_info.get("duration") or 0) / 60)
    travelers = max(int(request.get("travelers") or 1), 1)
    train_one_way = max(60.0, 0.45 * road_km)
    flight_one_way = max(450.0, 0.55 * road_km)
    if road_km <= 1400:
        mode, one_way = "高铁", round(train_one_way)
    else:
        mode, one_way = "飞机", round(flight_one_way)
    total = round(one_way * 2 * travelers)
    return {
        "cost": total,
        "mode": mode,
        "one_way_km": road_km,
        "travelers": travelers,
        "source": "amap_route",
        "source_label": SOURCE_LABELS["amap_route"],
        "note": (
            f"高德驾车路径 {road_km:.0f}km / 约 {duration_min} 分钟 / 过路费 ¥{tolls}；"
            f"{mode}往返估算 ¥{one_way}×2×{travelers} 人"
        ),
        "reference": {
            "road_distance_km": road_km,
            "road_duration_min": duration_min,
            "road_tolls_cny": tolls,
            "train_one_way_cny": round(train_one_way),
            "flight_one_way_cny": round(flight_one_way),
        },
    }


def get_travel_cost(request: dict) -> dict:
    origin = str(request.get("origin_city") or "").strip()
    destination = str(request.get("city") or "").strip()
    travelers = max(int(request.get("travelers") or 1), 1)
    if not origin or not destination or origin == destination:
        return {
            "cost": 0, "mode": "未计算", "one_way_km": None, "travelers": travelers,
            "source": "estimate", "source_label": SOURCE_LABELS["estimate"],
            "note": "未填出发地，不计城际路费" if not origin else "同城，无城际路费",
            "reference": {},
        }
    key = f"travel:{origin}:{destination}:{travelers}:{request.get('dates') or ''}:{settings.travel_mcp_cmd or ''}"
    cached = _cache_get(key)
    if cached is not None:
        return cached

    if _realtime_enabled() and settings.travel_mcp_cmd:
        try:
            payload = mcp_pool.call_tool(
                settings.travel_mcp_cmd,
                settings.travel_mcp_tool,
                _travel_args(request),
                server_name="travel",
                timeout=settings.mcp_timeout_sec,
            )
            result = _normalize_mcp_travel(payload, request)
            _cache_set(key, result)
            return result
        except Exception as exc:  # noqa: BLE001
            print(f"[provider] travel MCP failed, fallback: {type(exc).__name__}: {exc}", flush=True)

    if _realtime_enabled():
        route = _amap_route(request)
        if route is not None:
            _cache_set(key, route)
            return route

    center_a = city_center(origin)
    center_b = city_center(destination)
    distance = haversine_km(center_a[0], center_a[1], center_b[0], center_b[1]) if center_a and center_b else 0.0
    tier = _tier_estimate(distance)
    result = {
        "cost": round(tier["one_way"] * 2 * travelers),
        "mode": tier["mode"],
        "one_way_km": round(distance, 1),
        "travelers": travelers,
        "source": "estimate",
        "source_label": SOURCE_LABELS["estimate"],
        "note": f"{origin}→{destination} 约 {distance:.0f}km，{tier['mode']}估算",
        "reference": {},
    }
    _cache_set(key, result)
    return result


# ---------------- 酒店 ----------------

def _hotel_nights(request: dict) -> int:
    return max(int(request.get("days") or 1) - 1, 0)


def _hotel_estimate(request: dict) -> dict:
    level = clamp_hotel_level(request.get("hotel_level"))
    nights = _hotel_nights(request)
    guests = max(int(request.get("travelers") or 1), 1)
    rooms = math.ceil(guests / 2)
    factor = city_factor(request.get("city"))
    unit_price = round(HOTEL_BASE_PER_NIGHT[level] * factor)
    hotels = [
        {
            "name": f"{option}酒店（估算均价）",
            "level": option,
            "price_per_night": round(HOTEL_BASE_PER_NIGHT[option] * factor),
            "rooms": rooms,
            "nights": nights,
            "total": round(HOTEL_BASE_PER_NIGHT[option] * factor) * rooms * nights,
            "source": "estimate",
        }
        for option in ("经济型", "舒适型", "豪华型")
    ]
    return {
        "level": level,
        "nights": nights,
        "rooms": rooms,
        "price_per_night": unit_price,
        "total": unit_price * rooms * nights,
        "hotels": hotels,
        "source": "estimate",
        "source_label": SOURCE_LABELS["estimate"],
        "note": f"{level}基准 ¥{HOTEL_BASE_PER_NIGHT[level]}/晚 × 城市系数 {factor}",
    }


def _hotel_from_catalog(request: dict) -> dict | None:
    """高德酒店名录：真实酒店名称/评分/地址 + 估算房价（无携程/MCP 时的默认来源）。"""
    try:
        from app.hotels.catalog import list_hotels

        catalog = list_hotels(
            str(request.get("city") or ""),
            level=request.get("hotel_level"),
            nights=_hotel_nights(request),
            guests=max(int(request.get("travelers") or 1), 1),
            limit=5,
            preferred_name=request.get("hotel_name"),
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[provider] hotel catalog failed: {type(exc).__name__}: {exc}", flush=True)
        return None
    chosen = catalog.get("recommended")
    if not chosen:
        return None
    return {
        "level": chosen["level"],
        "nights": chosen["nights"],
        "rooms": chosen["rooms"],
        "price_per_night": chosen["price_per_night"],
        "total": chosen["total"],
        "hotel_name": chosen["name"],
        "hotel_rating": chosen.get("rating"),
        "hotel_address": chosen.get("address"),
        "hotel_tel": chosen.get("tel"),
        "hotel_photo": chosen.get("photo"),
        "hotel_distance_km": chosen.get("distance_km"),
        "hotels": catalog["hotels"],
        "source": "amap_hotels",
        "source_label": "高德酒店名录（估算价）",
        "note": catalog.get("note") or "高德酒店真实名称 + 估算房价",
    }


def _extract_prices(payload: Any) -> list[dict]:
    """从任意嵌套 JSON 里提取 {name, price}，兼容不同携程/第三方接口结构。"""
    results: list[dict] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            price = None
            for key in ("price", "minPrice", "min_price", "lowestPrice", "amount", "salePrice"):
                if key in node and node[key] not in (None, "", 0, "0"):
                    try:
                        price = float(str(node[key]).replace("¥", "").replace(",", ""))
                        break
                    except (TypeError, ValueError):
                        price = None
            if price is not None and price > 0:
                name = node.get("hotelName") or node.get("name") or node.get("hotel_name") or "酒店"
                results.append({"name": str(name), "price_per_night": round(price)})
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(payload)
    return results


def _ctrip_hotel(request: dict) -> dict | None:
    if not settings.ctrip_hotel_api_url or not settings.ctrip_hotel_api_key:
        return None
    level = clamp_hotel_level(request.get("hotel_level"))
    nights = _hotel_nights(request)
    guests = max(int(request.get("travelers") or 1), 1)
    rooms = math.ceil(guests / 2)
    params = {
        "city": request.get("city"),
        "checkIn": request.get("dates") or "",
        "checkOut": "",
        "nights": nights,
        "level": level,
        "guests": guests,
    }
    url = settings.ctrip_hotel_api_url
    for param_key, param_value in params.items():
        url = url.replace("{" + param_key + "}", str(param_value))
    headers = {
        "Authorization": f"Bearer {settings.ctrip_hotel_api_key}",
        "X-Api-Key": settings.ctrip_hotel_api_key,
        "Accept": "application/json",
    }
    try:
        payload = _http_get_json(url, params, headers, timeout=5.0)
    except Exception:  # noqa: BLE001
        return None
    options = _extract_prices(payload)
    if not options:
        return None
    options.sort(key=lambda item: item["price_per_night"])
    chosen = options[0]
    total = chosen["price_per_night"] * rooms * nights
    return {
        "level": level,
        "nights": nights,
        "rooms": rooms,
        "price_per_night": chosen["price_per_night"],
        "total": total,
        "hotel_name": chosen.get("name"),
        "hotels": [
            {**item, "level": level, "rooms": rooms, "nights": nights,
             "total": item["price_per_night"] * rooms * nights, "source": "ctrip_api"}
            for item in options[:5]
        ],
        "source": "ctrip_api",
        "source_label": SOURCE_LABELS["ctrip_api"],
        "note": f"携程 API 返回 {len(options)} 条价格，取最低价",
    }


def _hotel_mcp(request: dict) -> dict | None:
    if not settings.hotel_mcp_cmd:
        return None
    nights = _hotel_nights(request)
    guests = max(int(request.get("travelers") or 1), 1)
    args = {
        "city": request.get("city"),
        "nights": nights,
        "level": clamp_hotel_level(request.get("hotel_level")),
        "guests": guests,
        "checkin": request.get("dates") or "",
    }
    payload = mcp_pool.call_tool(
        settings.hotel_mcp_cmd,
        settings.hotel_mcp_tool,
        args,
        server_name="hotel",
        timeout=settings.mcp_timeout_sec,
    )
    total = payload.get("total")
    hotels = payload.get("hotels") or []
    if total is None and hotels:
        total = hotels[0].get("total") or hotels[0].get("price_per_night")
    if total is None:
        raise MCPError(f"hotel MCP 返回缺少价格: {payload}")
    return {
        "level": clamp_hotel_level(request.get("hotel_level")),
        "nights": nights,
        "rooms": max(int(payload.get("rooms") or math.ceil(guests / 2)), 1),
        "price_per_night": payload.get("price_per_night"),
        "total": int(round(float(total))),
        "hotel_name": payload.get("hotel_name") or (hotels[0].get("name") if hotels else None),
        "hotels": hotels,
        "source": "mcp",
        "source_label": SOURCE_LABELS["mcp"],
        "note": str(payload.get("note") or "MCP 酒店查询"),
    }


def get_hotel_price(request: dict) -> dict:
    nights = _hotel_nights(request)
    if nights <= 0:
        return {
            "level": clamp_hotel_level(request.get("hotel_level")),
            "nights": 0,
            "rooms": 0,
            "price_per_night": 0,
            "total": 0,
            "hotels": [],
            "source": "estimate",
            "source_label": SOURCE_LABELS["estimate"],
            "note": "当日往返，无住宿",
        }
    key = (
        f"hotel:{request.get('city')}:{request.get('hotel_level')}:{request.get('hotel_name')}:{nights}:"
        f"{request.get('travelers')}:{request.get('dates')}:"
        f"{settings.ctrip_hotel_api_url}:{settings.hotel_mcp_cmd}"
    )
    cached = _cache_get(key)
    if cached is not None:
        return cached

    if _realtime_enabled():
        try:
            result = _ctrip_hotel(request)
        except Exception as exc:  # noqa: BLE001
            print(f"[provider] ctrip hotel failed, fallback: {type(exc).__name__}: {exc}", flush=True)
            result = None
        if result is not None:
            _cache_set(key, result)
            return result
        if settings.hotel_mcp_cmd:
            try:
                result = _hotel_mcp(request)
                _cache_set(key, result)
                return result
            except Exception as exc:  # noqa: BLE001
                print(f"[provider] hotel MCP failed, fallback: {type(exc).__name__}: {exc}", flush=True)

    catalog_result = _hotel_from_catalog(request)
    if catalog_result is not None:
        _cache_set(key, catalog_result)
        return catalog_result

    result = _hotel_estimate(request)
    _cache_set(key, result)
    return result


def provider_status() -> dict:
    return {
        "realtime": _realtime_enabled(),
        "ctrip_hotel_api": bool(settings.ctrip_hotel_api_url and settings.ctrip_hotel_api_key),
        "travel_mcp": bool(settings.travel_mcp_cmd),
        "hotel_mcp": bool(settings.hotel_mcp_cmd),
        "travel_tool": settings.travel_mcp_tool,
        "hotel_tool": settings.hotel_mcp_tool,
        "agent_mcp_servers": list(configured_agent_mcp_servers().keys()),
        "mcp_pool": mcp_pool.status(),
        "fallback": "高德路径+估算 / 本地估算",
        "cache_ttl_sec": CACHE_TTL_SEC,
    }
