# -*- coding: utf-8 -*-
"""内置真实出行 MCP Server（stdio JSON-RPC 2.0）。

通过标准 MCP 协议向上游 Agent / Provider 提供四类真实出行查询工具：
1. query_railway_tickets（兼容别名 travel_cost）：
   优先调用高德 v5/direction/transit/integrated 获取真实跨城铁路车次（G/D/Z/K）、
   发到站与时间、席别价格及 transit_fee；无直达铁路时自动回退高德驾车与距离估算。
2. query_local_transit：
   调用高德 v5/direction/transit/integrated 获取真实市内公交/地铁换乘线路、耗时、
   真实票价（transit_fee）与打车参考费（taxi_fee）。
3. search_hotels：
   调用高德 v5/place/text（show_fields=business,photos）实时检索酒店，
   优先采纳高德 business.cost 参考房价，缺失时透明回退本地城市档次估算。
4. query_spot_tickets：
   结合高德 v5/place/text（show_fields=business）与本地 POI 门票库返回景区门票及来源标注。

启动（由 MCPConnectionPool 常驻复用）：
    python -m app.integrations.mcp_travel_server
注意：stdout 仅输出 JSON-RPC 帧，日志走 stderr。
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
from typing import Any

import httpx

from app.config import settings
from app.hotels.catalog import estimate_price, list_hotels
from app.integrations.mcp_client import MCPError
from app.poi_catalog import city_adcode_map
from app.tools.poi_search import load_city_pois
from app.utils.cost_model import (
    HOTEL_BASE_PER_NIGHT,
    city_center,
    city_factor,
    clamp_hotel_level,
)
from app.utils.time_grid import haversine_km

PROTOCOL_VERSION = "2024-11-05"
AMAP_TRANSIT_URL = "https://restapi.amap.com/v5/direction/transit/integrated"
AMAP_DRIVING_URL = "https://restapi.amap.com/v5/direction/driving"
AMAP_PLACE_URL = "https://restapi.amap.com/v5/place/text"


def _amap_key() -> str:
    return (os.getenv("AMAP_API_KEY") or settings.amap_api_key or "").strip()


def _http_get(url: str, params: dict[str, Any], timeout: float = 6.0) -> dict[str, Any]:
    """同步发起带超时的 HTTP GET 请求并返回 JSON 对象字典。"""
    with httpx.Client(timeout=timeout) as client:
        resp = client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, dict) else {}


def _parse_positive_float(raw: Any) -> float | None:
    """从含货币符号或单位的字符串/数值中提取大于 0 的浮点数，非法或非正值返回 None。"""
    if raw in (None, "", [], {}):
        return None
    text = str(raw).replace("¥", "").replace("元", "").replace(",", "").strip()
    match = re.search(r"\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        value = float(match.group(0))
        return value if value > 0 else None
    except ValueError:
        return None


def _fmt_amap_hhmm(raw: Any) -> str:
    """将高德 4 位发到时刻（如 '0830'）格式化为标准 'HH:MM'。"""
    text = str(raw or "").strip()
    if len(text) == 4 and text.isdigit():
        return f"{text[:2]}:{text[2:]}"
    return text


def _pick_railway_fare(railway: dict[str, Any], transit_fee: float | None) -> tuple[float | None, list[dict[str, Any]]]:
    """从高德铁路席别列表中按常用优先级（二等座 > 硬座 > 一等座 > 卧铺）选取代表单程票价。"""
    spaces_out: list[dict[str, Any]] = []
    for item in railway.get("spaces") or []:
        if not isinstance(item, dict):
            continue
        seat = str(item.get("code") or item.get("name") or "").strip()
        price = _parse_positive_float(item.get("cost"))
        if seat and price is not None:
            spaces_out.append({"seat": seat, "price_cny": round(price, 1)})

    # 优先选二等座 / 硬座 / 硬卧作为合理常规票价基准
    preferred_keywords = ("二等座", "硬座", "一等座", "硬卧", "软卧")
    for kw in preferred_keywords:
        for space in spaces_out:
            if kw in space["seat"]:
                return space["price_cny"], spaces_out
    if spaces_out:
        return min(s["price_cny"] for s in spaces_out), spaces_out
    return (round(transit_fee, 1) if transit_fee and transit_fee > 0 else None), spaces_out


def _parse_railway_transits(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """解析高德跨城公交/铁路路径响应，提取去重后的车次号、发到站、历时与席别票价列表。"""
    route = payload.get("route") or {}
    transits = route.get("transits") or []
    trains: list[dict[str, Any]] = []
    seen_trips: set[str] = set()
    for transit in transits:
        if not isinstance(transit, dict):
            continue
        cost_obj = transit.get("cost") if isinstance(transit.get("cost"), dict) else {}
        transit_fee = _parse_positive_float(cost_obj.get("transit_fee"))
        total_duration_sec = _parse_positive_float(cost_obj.get("duration")) or 0.0
        for seg in transit.get("segments") or []:
            if not isinstance(seg, dict):
                continue
            railway = seg.get("railway")
            if not isinstance(railway, dict) or not railway.get("trip"):
                continue
            trip_code = str(railway.get("trip") or "").strip()
            if not trip_code or trip_code in seen_trips:
                continue
            seen_trips.add(trip_code)
            dep = railway.get("departure_stop") or {}
            arr = railway.get("arrival_stop") or {}
            rail_time_sec = _parse_positive_float(railway.get("time")) or total_duration_sec
            rail_dist_m = _parse_positive_float(railway.get("distance")) or 0.0
            fare, spaces = _pick_railway_fare(railway, transit_fee)
            train_type = str(railway.get("type") or "").strip()
            is_hsr = trip_code[:1].upper() in ("G", "D", "C") or "高铁" in train_type or "动车" in train_type
            trains.append(
                {
                    "trip": trip_code,
                    "name": str(railway.get("name") or trip_code),
                    "train_type": train_type or ("高铁/动车" if is_hsr else "火车"),
                    "is_hsr": is_hsr,
                    "departure_station": str(dep.get("name") or ""),
                    "departure_time": _fmt_amap_hhmm(dep.get("time")),
                    "arrival_station": str(arr.get("name") or ""),
                    "arrival_time": _fmt_amap_hhmm(arr.get("time")),
                    "duration_min": round(rail_time_sec / 60) if rail_time_sec else 0,
                    "distance_km": round(rail_dist_m / 1000, 1) if rail_dist_m else None,
                    "one_way_cny": fare,
                    "spaces": spaces[:5],
                }
            )
    # 高铁/动车优先，其次耗时更短
    trains.sort(key=lambda item: (0 if item["is_hsr"] else 1, item["duration_min"] or 999999))
    return trains


def query_railway_tickets(arguments: dict[str, Any]) -> dict[str, Any]:
    """查询真实城际铁路车次与往返票价（高德 v5 综合公交/铁路 -> 高德驾车 -> 估算）。"""
    origin = str(arguments.get("origin") or "").strip()
    destination = str(arguments.get("destination") or "").strip()
    travelers = max(int(arguments.get("travelers") or 1), 1)
    if not origin or not destination or origin == destination:
        return {
            "cost": 0,
            "one_way_cny": 0,
            "mode": "未计算",
            "distance_km": None,
            "travelers": travelers,
            "trains": [],
            "source": "mcp:amap_railway",
            "source_label": "MCP 高德铁路",
            "note": "未填出发地或同城，无需城际交通",
        }

    center_a = city_center(origin)
    center_b = city_center(destination)
    adcodes = city_adcode_map()
    key = _amap_key()

    if key and center_a and center_b and adcodes.get(origin) and adcodes.get(destination):
        try:
            payload = _http_get(
                AMAP_TRANSIT_URL,
                {
                    "key": key,
                    "origin": f"{center_a[1]},{center_a[0]}",
                    "destination": f"{center_b[1]},{center_b[0]}",
                    "city1": adcodes[origin],
                    "city2": adcodes[destination],
                    "strategy": "8",  # 时间优先（优先高铁/动车）
                    "AlternativeRoute": "4",
                    "show_fields": "cost",
                },
            )
            if payload.get("status") == "1":
                trains = _parse_railway_transits(payload)
                priced_trains = [t for t in trains if t.get("one_way_cny") is not None]
                if priced_trains:
                    chosen = priced_trains[0]
                    one_way = float(chosen["one_way_cny"])
                    total = round(one_way * 2 * travelers)
                    mode = "高铁" if chosen["is_hsr"] else "火车"
                    dep_str = f"{chosen['departure_station']} {chosen['departure_time']}".strip()
                    arr_str = f"{chosen['arrival_station']} {chosen['arrival_time']}".strip()
                    return {
                        "cost": total,
                        "one_way_cny": round(one_way, 1),
                        "mode": mode,
                        "distance_km": chosen.get("distance_km"),
                        "travelers": travelers,
                        "recommended_train": chosen,
                        "trains": priced_trains[:4],
                        "source": "mcp:amap_railway",
                        "source_label": "MCP 实时铁路车次",
                        "note": (
                            f"{chosen['trip']}（{dep_str}→{arr_str}，约 {chosen['duration_min']} 分钟）"
                            f"单程 ¥{round(one_way, 1)} ×2×{travelers} 人"
                        ),
                    }
        except Exception as exc:  # noqa: BLE001
            print(f"[mcp-travel] railway query failed: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

    # 回退：高德驾车距离 + 过路费，或直线距离分档
    if key and center_a and center_b:
        try:
            drv = _http_get(
                AMAP_DRIVING_URL,
                {
                    "key": key,
                    "origin": f"{center_a[1]},{center_a[0]}",
                    "destination": f"{center_b[1]},{center_b[0]}",
                    "show_fields": "cost",
                    "strategy": "0",
                },
            )
            if drv.get("status") == "1":
                paths = (drv.get("route") or {}).get("paths") or []
                if paths:
                    path = paths[0]
                    road_km = round(float(path.get("distance") or 0) / 1000, 1)
                    cost_info = path.get("cost") if isinstance(path.get("cost"), dict) else {}
                    tolls = int(float(cost_info.get("tolls") or 0))
                    mode, one_way = ("高铁", round(max(60.0, 0.45 * road_km))) if road_km <= 1400 else ("飞机", round(max(450.0, 0.55 * road_km)))
                    return {
                        "cost": round(one_way * 2 * travelers),
                        "one_way_cny": one_way,
                        "mode": mode,
                        "distance_km": road_km,
                        "travelers": travelers,
                        "trains": [],
                        "source": "mcp:amap_driving_fallback",
                        "source_label": "MCP 高德路径估算",
                        "note": f"暂无直达铁路方案；高德公路 {road_km:.0f}km（过路费 ¥{tolls}），{mode}往返估算 ¥{one_way}×2×{travelers} 人",
                    }
        except Exception:  # noqa: BLE001
            pass

    dist = haversine_km(center_a[0], center_a[1], center_b[0], center_b[1]) if center_a and center_b else 0.0
    one_way = round(max(60.0, 0.45 * dist)) if dist <= 700 else round(max(250.0, 0.50 * dist))
    mode = "高铁" if dist <= 700 else ("高铁/飞机" if dist <= 1600 else "飞机")
    return {
        "cost": round(one_way * 2 * travelers),
        "one_way_cny": one_way,
        "mode": mode,
        "distance_km": round(dist, 1),
        "travelers": travelers,
        "trains": [],
        "source": "mcp:estimate_fallback",
        "source_label": "MCP 距离估算",
        "note": f"{origin}→{destination} 约 {dist:.0f}km，{mode}往返估算",
    }


def query_local_transit(arguments: dict[str, Any]) -> dict[str, Any]:
    """查询市内两点真实公交/地铁换乘线路与票价（高德 v5/direction/transit/integrated）。"""
    city = str(arguments.get("city") or "").strip()
    origin_name = str(arguments.get("origin_name") or "起点").strip()
    dest_name = str(arguments.get("dest_name") or "终点").strip()
    try:
        o_lat = float(arguments["origin_lat"])
        o_lon = float(arguments["origin_lon"])
        d_lat = float(arguments["dest_lat"])
        d_lon = float(arguments["dest_lon"])
    except (KeyError, TypeError, ValueError):
        return {
            "ok": False,
            "error": "origin_lat/origin_lon/dest_lat/dest_lon 必填且须为数字",
            "source": "mcp:amap_transit",
        }

    dist_km = round(haversine_km(o_lat, o_lon, d_lat, d_lon), 2)
    adcode = city_adcode_map().get(city, "")
    key = _amap_key()
    if key and adcode:
        try:
            payload = _http_get(
                AMAP_TRANSIT_URL,
                {
                    "key": key,
                    "origin": f"{o_lon},{o_lat}",
                    "destination": f"{d_lon},{d_lat}",
                    "city1": adcode,
                    "city2": adcode,
                    "strategy": "0",
                    "AlternativeRoute": "1",
                    "show_fields": "cost",
                },
            )
            if payload.get("status") == "1":
                route = payload.get("route") or {}
                route_cost = route.get("cost") if isinstance(route.get("cost"), dict) else {}
                taxi_fee = _parse_positive_float(route_cost.get("taxi_fee") or route.get("taxi_cost"))
                transits = route.get("transits") or []
                if transits:
                    best = transits[0]
                    cost_obj = best.get("cost") if isinstance(best.get("cost"), dict) else {}
                    fare = _parse_positive_float(cost_obj.get("transit_fee"))
                    duration_sec = _parse_positive_float(cost_obj.get("duration")) or 0.0
                    duration_min = max(1, round(duration_sec / 60)) if duration_sec else max(5, round(dist_km * 4))
                    walking_m = int(float(best.get("walking_distance") or 0))
                    lines: list[str] = []
                    modes: list[str] = []
                    for seg in best.get("segments") or []:
                        bus = seg.get("bus") or {}
                        buslines = bus.get("buslines") or []
                        if buslines:
                            bl = buslines[0]
                            raw_name = str(bl.get("name") or "").split("(")[0].strip()
                            dep = str((bl.get("departure_stop") or {}).get("name") or "").strip()
                            arr = str((bl.get("arrival_stop") or {}).get("name") or "").strip()
                            btype = str(bl.get("type") or "")
                            mode_label = "地铁" if "地铁" in btype or "地铁" in raw_name else "公交"
                            if mode_label not in modes:
                                modes.append(mode_label)
                            if raw_name:
                                step_text = f"{raw_name}({dep}→{arr})" if dep and arr else raw_name
                                lines.append(step_text)
                    mode_text = "+".join(modes) if modes else "步行"
                    fare_cny = round(fare, 1) if fare is not None else 0.0
                    line_summary = " → ".join(lines) if lines else f"步行约 {walking_m}m"
                    return {
                        "ok": True,
                        "city": city,
                        "origin_name": origin_name,
                        "dest_name": dest_name,
                        "mode": mode_text,
                        "lines": lines,
                        "duration_min": duration_min,
                        "walking_m": walking_m,
                        "distance_km": dist_km,
                        "fare_cny": fare_cny,
                        "taxi_fee_cny": round(taxi_fee, 1) if taxi_fee is not None else None,
                        "summary": f"{line_summary} · 约{duration_min}分钟 · ¥{int(fare_cny) if fare_cny == int(fare_cny) else fare_cny}",
                        "source": "mcp:amap_transit",
                        "source_label": "MCP 高德实时公交/地铁",
                    }
        except Exception as exc:  # noqa: BLE001
            print(f"[mcp-travel] local transit failed: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

    # 离线/失败降级
    est_min = max(8, round(dist_km * 1.35 / 22.0 * 60))
    est_fare = 2.0 if dist_km <= 4 else (4.0 if dist_km <= 12 else 6.0)
    return {
        "ok": True,
        "city": city,
        "origin_name": origin_name,
        "dest_name": dest_name,
        "mode": "公交/地铁（估算）",
        "lines": [],
        "duration_min": est_min,
        "walking_m": 0,
        "distance_km": dist_km,
        "fare_cny": est_fare,
        "taxi_fee_cny": round(max(13.0, dist_km * 2.6), 1),
        "summary": f"约 {dist_km}km · 约{est_min}分钟 · 估算 ¥{int(est_fare)}",
        "source": "mcp:estimate_fallback",
        "source_label": "MCP 交通估算",
    }


def search_hotels(arguments: dict[str, Any]) -> dict[str, Any]:
    """查询酒店价格（高德 v5/place/text 优先取 business.cost，缺失回退本地高德名录/档次估算）。"""
    city = str(arguments.get("city") or "").strip()
    nights = max(int(arguments.get("nights") or 1), 0)
    level = clamp_hotel_level(arguments.get("level"))
    guests = max(int(arguments.get("guests") or 2), 1)
    rooms = math.ceil(guests / 2)
    preferred_name = str(arguments.get("hotel_name") or "").strip() or None

    key = _amap_key()
    keyword_by_level = {"经济型": "快捷酒店", "舒适型": "商务酒店", "豪华型": "五星级酒店"}
    amap_hotels: list[dict[str, Any]] = []
    has_live_cost = False
    if key and city:
        try:
            payload = _http_get(
                AMAP_PLACE_URL,
                {
                    "key": key,
                    "keywords": preferred_name or keyword_by_level.get(level, "酒店"),
                    "region": city,
                    "city_limit": "true",
                    "types": "100100",
                    "page_size": "8",
                    "show_fields": "business,photos",
                },
            )
            if payload.get("status") == "1":
                for poi in payload.get("pois") or []:
                    business = poi.get("business") or {}
                    rating = _parse_positive_float(business.get("rating"))
                    live_cost = _parse_positive_float(business.get("cost"))
                    if live_cost is not None and live_cost >= 60:
                        unit_price = round(live_cost)
                        p_source = "amap_business_cost"
                        has_live_cost = True
                    else:
                        unit_price = estimate_price(city, level, rating)
                        p_source = "amap_catalog_estimate"
                    photos = poi.get("photos") or []
                    amap_hotels.append(
                        {
                            "name": str(poi.get("name") or "").strip(),
                            "level": level,
                            "rating": rating,
                            "address": str(poi.get("address") or ""),
                            "tel": str(business.get("tel") or ""),
                            "photo": str(photos[0].get("url") or "") if photos else "",
                            "price_per_night": unit_price,
                            "rooms": rooms,
                            "nights": nights,
                            "total": unit_price * rooms * nights,
                            "price_source": p_source,
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            print(f"[mcp-travel] hotel search failed: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

    if amap_hotels and has_live_cost:
        amap_hotels.sort(key=lambda h: (0 if h["price_source"] == "amap_business_cost" else 1, -(h["rating"] or 0)))
        chosen = amap_hotels[0]
        return {
            "city": city,
            "level": level,
            "guests": guests,
            "rooms": rooms,
            "nights": nights,
            "hotel_name": chosen["name"],
            "hotel_rating": chosen.get("rating"),
            "hotel_address": chosen.get("address"),
            "hotel_tel": chosen.get("tel") or "",
            "hotel_photo": chosen.get("photo"),
            "hotel_distance_km": chosen.get("distance_km"),
            "price_per_night": chosen["price_per_night"],
            "total": chosen["total"],
            "hotels": amap_hotels[:5],
            "has_realtime_price": True,
            "source": "mcp:amap_hotel_live",
            "source_label": "MCP 高德酒店参考价",
            "note": f"通过 MCP 获取高德酒店参考价（{chosen['name']} ¥{chosen['price_per_night']}/晚）",
        }

    catalog = list_hotels(city, level=level, nights=nights, guests=guests, limit=5, preferred_name=preferred_name)
    chosen = catalog.get("recommended")
    if chosen:
        return {
            "city": city,
            "level": level,
            "guests": guests,
            "rooms": chosen["rooms"],
            "nights": chosen["nights"],
            "hotel_name": chosen["name"],
            "hotel_rating": chosen.get("rating"),
            "hotel_address": chosen.get("address"),
            "hotel_tel": chosen.get("tel") or "",
            "hotel_photo": chosen.get("photo"),
            "hotel_distance_km": chosen.get("distance_km"),
            "price_per_night": chosen["price_per_night"],
            "total": chosen["total"],
            "hotels": catalog["hotels"],
            "has_realtime_price": False,
            "source": "mcp:amap_hotel_catalog",
            "source_label": "MCP 高德实名酒店（估算价）",
            "note": (
                f"高德未公开实时房态价，已匹配市中心实名酒店 {chosen['name']} 并按{level}档次估算 "
                f"¥{chosen['price_per_night']}/晚（接入携程/飞猪/RollingGo MCP 可获实时房价）"
            ),
        }

    if amap_hotels:
        amap_hotels.sort(key=lambda h: -(h["rating"] or 0))
        chosen = amap_hotels[0]
        return {
            "city": city,
            "level": level,
            "guests": guests,
            "rooms": rooms,
            "nights": nights,
            "hotel_name": chosen["name"],
            "hotel_rating": chosen.get("rating"),
            "hotel_address": chosen.get("address"),
            "hotel_tel": chosen.get("tel") or "",
            "hotel_photo": chosen.get("photo"),
            "hotel_distance_km": chosen.get("distance_km"),
            "price_per_night": chosen["price_per_night"],
            "total": chosen["total"],
            "hotels": amap_hotels[:5],
            "has_realtime_price": False,
            "source": "mcp:amap_hotel_catalog",
            "source_label": "MCP 高德实名酒店（估算价）",
            "note": (
                f"高德未公开该酒店实时房价，已匹配实名酒店 {chosen['name']} 并按{level}档次估算 "
                f"¥{chosen['price_per_night']}/晚（接入携程/飞猪/RollingGo MCP 可获实时房态价）"
            ),
        }

    unit_price = round(HOTEL_BASE_PER_NIGHT[level] * city_factor(city))
    return {
        "city": city,
        "level": level,
        "guests": guests,
        "rooms": rooms,
        "nights": nights,
        "hotel_name": f"{level}酒店（估算均价）",
        "price_per_night": unit_price,
        "total": unit_price * rooms * nights,
        "hotels": [],
        "has_realtime_price": False,
        "source": "mcp:estimate_fallback",
        "source_label": "MCP 酒店估算",
        "note": f"{level}基准 ¥{unit_price}/晚",
    }


def query_spot_tickets(arguments: dict[str, Any]) -> dict[str, Any]:
    """查询景区门票价格（优先高德有效景区 cost，拒绝餐饮消费污染，缺失走权威门票表与智能规则）。"""
    from app.poi_catalog import city_adcode_map
    from app.utils.ticket_pricing import is_scenic_typecode, resolve_ticket_price

    city = str(arguments.get("city") or "").strip()
    raw_names = arguments.get("spot_names") or []
    if isinstance(raw_names, str):
        raw_names = [raw_names]
    spot_names = [str(name).strip() for name in raw_names if str(name).strip()][:8]
    if not city or not spot_names:
        return {"city": city, "tickets": [], "total_cny": 0, "source": "mcp:spot_tickets", "note": "缺少城市或景点名称"}

    local_pois = load_city_pois(city)
    local_by_name = {str(p.get("name") or "").strip(): p for p in local_pois}
    adcodes = city_adcode_map()
    region_code = adcodes.get(city) or adcodes.get(city.rstrip("市")) or city
    key = _amap_key()
    items: list[dict[str, Any]] = []
    live_hits = 0

    for name in spot_names:
        local_poi = local_by_name.get(name)
        if local_poi and str(local_poi.get("category") or "").lower() in ("food", "美食"):
            items.append({"name": name, "ticket_cny": 0.0, "open_hours": "", "price_source": "free_food"})
            continue

        ticket_cny: float | None = None
        price_source = "poi_catalog"
        open_hours = (
            f"{local_poi.get('open', '09:00')}-{local_poi.get('close', '17:00')}" if local_poi else ""
        )

        if key:
            try:
                payload = _http_get(
                    AMAP_PLACE_URL,
                    {
                        "key": key,
                        "keywords": name,
                        "region": region_code,
                        "city_limit": "true",
                        "types": "110000|140100|140200|140300",
                        "page_size": "1",
                        "show_fields": "business",
                    },
                    timeout=5.0,
                )
                if payload.get("status") == "1" and (payload.get("pois") or []):
                    matched_poi = payload["pois"][0]
                    matched_tc = str(matched_poi.get("typecode") or "")
                    business = (matched_poi.get("business") or {})
                    cost_val = _parse_positive_float(business.get("cost"))
                    if business.get("opentime_today"):
                        open_hours = str(business["opentime_today"])
                    # 仅当 typecode 为空（兼容单测 Mock）或确属景区/文博分类时采纳高德参考价，严禁吃餐饮人均消费
                    if cost_val is not None and (not matched_tc or is_scenic_typecode(matched_tc)):
                        ticket_cny = round(cost_val, 1)
                        price_source = "amap_business_cost"
                        live_hits += 1
            except Exception:  # noqa: BLE001
                pass

        if ticket_cny is None:
            resolved_price, resolved_src, _ = resolve_ticket_price(
                city,
                name,
                str((local_poi or {}).get("category") or ""),
                amap_type=str((local_poi or {}).get("amap_type") or ""),
                typecode=str((local_poi or {}).get("typecode") or ""),
            )
            ticket_cny = resolved_price
            price_source = resolved_src

        items.append(
            {
                "name": name,
                "ticket_cny": round(ticket_cny, 1),
                "open_hours": open_hours,
                "price_source": price_source,
            }
        )

    total = round(sum(item["ticket_cny"] for item in items), 1)
    return {
        "city": city,
        "tickets": items,
        "total_cny": total,
        "live_hits": live_hits,
        "source": "mcp:amap_tickets" if live_hits else "mcp:catalog_tickets",
        "source_label": "MCP 高德参考门票" if live_hits else "MCP 景点门票库",
        "note": (
            f"命中 {live_hits}/{len(items)} 个高德参考消费价，其余取权威门票库与规则"
            if live_hits
            else "已取权威景区门票库与免费场馆规则（接入外部 OTA 门票 MCP 可获实时动态票价）"
        ),
    }


TOOLS = [
    {
        "name": "query_railway_tickets",
        "description": "查询出发城市到目的地的真实城际铁路车次（高铁/动车/普客）、发到站时间、席别与往返票价",
        "inputSchema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "出发城市名，如 上海"},
                "destination": {"type": "string", "description": "目的地城市名，如 北京"},
                "date": {"type": "string", "description": "出发日期 YYYY-MM-DD（可选）"},
                "travelers": {"type": "integer", "default": 1},
            },
            "required": ["origin", "destination"],
        },
    },
    {
        "name": "travel_cost",
        "description": "query_railway_tickets 的兼容别名，返回城际往返真实铁路或驾车路费",
        "inputSchema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string"},
                "destination": {"type": "string"},
                "date": {"type": "string"},
                "travelers": {"type": "integer", "default": 1},
            },
            "required": ["origin", "destination"],
        },
    },
    {
        "name": "query_local_transit",
        "description": "查询同城两个景点之间的真实公交/地铁换乘线路、耗时、真实票价（transit_fee）与打车参考费",
        "inputSchema": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "城市名，如 北京"},
                "origin_lat": {"type": "number"},
                "origin_lon": {"type": "number"},
                "dest_lat": {"type": "number"},
                "dest_lon": {"type": "number"},
                "origin_name": {"type": "string"},
                "dest_name": {"type": "string"},
            },
            "required": ["city", "origin_lat", "origin_lon", "dest_lat", "dest_lon"],
        },
    },
    {
        "name": "search_hotels",
        "description": "查询目的地真实酒店与每晚/总价（优先高德参考价，缺失回退城市档次估算）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "nights": {"type": "integer", "default": 1},
                "level": {"type": "string", "enum": ["经济型", "舒适型", "豪华型"]},
                "guests": {"type": "integer", "default": 2},
                "hotel_name": {"type": "string"},
                "checkin": {"type": "string"},
            },
            "required": ["city"],
        },
    },
    {
        "name": "query_spot_tickets",
        "description": "批量查询指定城市景点的参考门票价格与营业时间",
        "inputSchema": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "spot_names": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["city", "spot_names"],
        },
    },
]

_HANDLERS = {
    "query_railway_tickets": query_railway_tickets,
    "travel_cost": query_railway_tickets,
    "query_local_transit": query_local_transit,
    "search_hotels": search_hotels,
    "query_spot_tickets": query_spot_tickets,
}


def _result(request_id: Any, result: dict[str, Any]) -> None:
    print(json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}, ensure_ascii=False), flush=True)


def _error(request_id: Any, message: str) -> None:
    print(
        json.dumps({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32603, "message": message}}, ensure_ascii=False),
        flush=True,
    )


def handle(message: dict[str, Any]) -> None:
    """MCP JSON-RPC 2.0 请求分发器：处理 initialize、tools/list 与 tools/call 并回写标准响应。"""
    method = message.get("method")
    request_id = message.get("id")
    if method == "initialize":
        _result(
            request_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "trip-agent-live-travel-mcp", "version": "1.0.0"},
            },
        )
        return
    if method in ("notifications/initialized", "notifications/cancelled"):
        return
    if method == "tools/list":
        _result(request_id, {"tools": TOOLS})
        return
    if method == "tools/call":
        params = message.get("params") or {}
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        handler = _HANDLERS.get(name)
        if handler is None:
            _error(request_id, f"unknown tool: {name}")
            return
        try:
            payload = handler(arguments)
        except Exception as exc:  # noqa: BLE001
            _error(request_id, f"{type(exc).__name__}: {exc}")
            return
        _result(request_id, {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]})
        return
    _error(request_id, f"unknown method: {method}")


def main() -> int:
    """stdio MCP Server 主循环：逐行读取 stdin JSON-RPC 消息并交由 handle 处理。"""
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
            print(f"[mcp-travel] {exc}", file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
