# -*- coding: utf-8 -*-
"""费用与实时交通查询 provider：12306/旅行 MCP / 高德实时 MCP / 携程 API / 本地估算。

优先级：
- 城际路费（含真实车次/时刻/票价）：
    12306/铁路 MCP（RAILWAY_MCP_CMD，例如 npx -y 12306-mcp）
    → 自定义旅行 MCP（TRAVEL_MCP_CMD，工具名 TRAVEL_MCP_TOOL，默认 travel_cost）
    → 内置高德实时旅行 MCP（mcp_travel_server.query_railway_tickets，需 AMAP_API_KEY 且 USE_LIVE_TRAVEL_MCP=1）
    → 高德驾车路径（真实距离/过路费）+ 火车/飞机估算
    → 纯距离分档估算
- 市内公交/地铁：
    内置高德实时旅行 MCP（mcp_travel_server.query_local_transit，返回真实地铁/公交线路、耗时、transit_fee、taxi_fee）
    → 离线/未配置时返回 None（由 cost_model 使用分档估算）
- 酒店：
    携程酒店 API（CTRIP_HOTEL_API_URL + CTRIP_HOTEL_API_KEY）
    → 外部酒店 MCP（HOTEL_MCP_CMD，工具名 HOTEL_MCP_TOOL，默认 search_hotels）
    → 内置高德实时旅行 MCP（mcp_travel_server.search_hotels，优先取 business.cost，缺失透明标估算）
    → 本地高德酒店名录（真实酒店名/评分 + 档次估算）
    → 纯本地估算
- 景区门票：
    外部门票 MCP（TICKET_MCP_CMD，工具名 TICKET_MCP_TOOL，默认 query_spot_tickets）
    → 内置高德实时旅行 MCP（mcp_travel_server.query_spot_tickets，仅采纳有效 business.cost）
    → 本地 POI 门票库

降级原则：任何外部查询失败/超时自动回退，不阻塞行程生成；结果均带 source / source_label 便于前端透明展示。
缓存：进程内 TTL 30 分钟，避免同一行程重复打外部接口。
"""
from __future__ import annotations

import datetime as dt
import math
import os
import re
import sys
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
    "mcp_12306": "MCP 12306 实时余票",
    "mcp:amap_railway": "MCP 实时铁路车次",
    "mcp:amap_transit": "MCP 高德实时公交/地铁",
    "mcp:amap_hotel_live": "MCP 高德酒店参考价",
    "mcp:amap_hotel_catalog": "MCP 高德实名酒店（估算价）",
    "mcp_ticket": "MCP 实时门票",
    "mcp:amap_tickets": "MCP 高德参考门票",
    "amap_route": "高德实时路径+估算",
    "estimate": "本地估算",
}


def _realtime_enabled() -> bool:
    """检查 COST_REALTIME 环境变量开关，决定是否允许访问外部实时票价/房价数据源。"""
    raw = os.getenv("COST_REALTIME", "1").lower()
    return raw not in ("0", "false", "no", "off")


def _effective_cmd(env_name: str, fallback: str) -> str:
    """读取外部 MCP 启动命令（优先实时环境变量，允许显式设空字符串覆盖配置默认值）。"""
    if env_name in os.environ:
        return os.getenv(env_name, "").strip()
    return (fallback or "").strip()


def _use_live_travel_mcp() -> bool:
    """判断是否同时启用内置实时出行 MCP 开关且配置了可用的高德 Web Service Key。"""
    if "USE_LIVE_TRAVEL_MCP" in os.environ:
        enabled = os.getenv("USE_LIVE_TRAVEL_MCP", "1").lower() not in ("0", "false", "no", "off")
    else:
        enabled = bool(settings.use_live_travel_mcp)
    has_key = bool((os.getenv("AMAP_API_KEY") or settings.amap_api_key or "").strip())
    return enabled and has_key


def _live_travel_mcp_cmd() -> list[str] | None:
    """在实时模式与高德 Key 均就绪时返回内置 mcp_travel_server 启动命令，否则返回 None。"""
    if not _realtime_enabled() or not _use_live_travel_mcp():
        return None
    return [sys.executable, "-m", "app.integrations.mcp_travel_server"]


def _cache_get(key: str) -> dict | None:
    """读取 30 分钟 TTL 内存价格/车次缓存，过期条目自动剔除。"""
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


# ---------------- 城际路费（12306 MCP / 高德铁路 MCP / 高德驾车 / 估算） ----------------

def _tier_estimate(distance_km: float) -> dict:
    """按城际直线距离分档（<=700km 高铁 / <=1600km 高铁或飞机 / >1600km 飞机）估算单程基础票价。"""
    if distance_km <= 700:
        mode, rate, minimum = "高铁", 0.45, 60.0
    elif distance_km <= 1600:
        mode, rate, minimum = "高铁/飞机", 0.50, 250.0
    else:
        mode, rate, minimum = "飞机", 0.55, 450.0
    one_way = max(minimum, rate * distance_km)
    return {"mode": mode, "one_way": round(one_way), "rate": rate, "minimum": minimum}


def _extract_travel_date(raw: Any) -> str:
    """从请求 dates 字段提取不早于今天的 YYYY-MM-DD 出行日；缺失或已过期时默认取明天。"""
    text = str(raw or "")
    match = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    today = dt.date.today()
    if match:
        try:
            parsed = dt.date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            if parsed >= today:
                return parsed.isoformat()
        except ValueError:
            pass
    return (today + dt.timedelta(days=1)).isoformat()


def _travel_args(request: dict) -> dict:
    return {
        "origin": str(request.get("origin_city") or ""),
        "destination": str(request.get("city") or ""),
        "travelers": max(int(request.get("travelers") or 1), 1),
        "date": _extract_travel_date(request.get("dates")) if request.get("dates") else None,
    }


def _parse_12306_station_codes(payload: Any, origin: str, destination: str) -> tuple[str | None, str | None]:
    """兼容 12306-mcp get-station-code-of-citys / get-station-code-by-names 的 JSON 或文本输出。"""
    codes: dict[str, str] = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            # 例: {"上海": {"station_code": "SHH"}, "北京": {"station_code": "BJP"}}
            for key, val in node.items():
                if isinstance(val, str) and re.fullmatch(r"[A-Z]{3}", val.strip()):
                    codes[str(key).strip()] = val.strip()
                elif isinstance(val, dict):
                    code = val.get("station_code") or val.get("code") or val.get("telecode")
                    if isinstance(code, str) and re.fullmatch(r"[A-Z]{3}", code.strip()):
                        codes[str(key).strip()] = code.strip()
                        sname = val.get("station_name") or val.get("name")
                        if isinstance(sname, str) and sname.strip():
                            codes[sname.strip()] = code.strip()
                    walk(val)
                elif isinstance(val, list):
                    walk(val)
            sname = node.get("station_name") or node.get("city") or node.get("name")
            code = node.get("station_code") or node.get("code") or node.get("telecode")
            if isinstance(sname, str) and isinstance(code, str) and re.fullmatch(r"[A-Z]{3}", code.strip()):
                codes[sname.strip()] = code.strip()
        elif isinstance(node, list):
            for item in node:
                walk(item)

    if isinstance(payload, (dict, list)):
        walk(payload)

    def lookup(city_name: str) -> str | None:
        if city_name in codes:
            return codes[city_name]
        for key, code in codes.items():
            if city_name in key or key in city_name:
                return code
        return None

    from_code, to_code = lookup(origin), lookup(destination)
    if (not from_code or not to_code) and isinstance(payload, dict) and isinstance(payload.get("text"), str):
        text = payload["text"]
        for label, target in ((origin, "from"), (destination, "to")):
            if (target == "from" and from_code) or (target == "to" and to_code):
                continue
            m = re.search(rf"{re.escape(label)}[^A-Z\n]{{0,20}}\b([A-Z]{{3}})\b", text)
            if m:
                if target == "from":
                    from_code = m.group(1)
                else:
                    to_code = m.group(1)
    return from_code, to_code


def _parse_duration_min(text: str, dep_time: str, arr_time: str) -> int:
    """解析车次历时为分钟数（依次兼容中文小时分、HH:MM 历时及发到时刻跨午夜差值）。"""
    m_cn = re.search(r"(\d+)\s*(?:小时|时)\s*(\d+)?\s*(?:分|分钟)?", text)
    if m_cn:
        return int(m_cn.group(1)) * 60 + int(m_cn.group(2) or 0)
    m_hm = re.search(r"历时[:：\s]*(\d{1,2}):(\d{2})", text)
    if m_hm:
        return int(m_hm.group(1)) * 60 + int(m_hm.group(2))
    if dep_time and arr_time:
        try:
            dh, dm = (int(x) for x in dep_time.split(":"))
            ah, am = (int(x) for x in arr_time.split(":"))
            diff = (ah * 60 + am) - (dh * 60 + dm)
            return diff if diff > 0 else diff + 24 * 60
        except ValueError:
            pass
    return 0


def _parse_12306_tickets(payload: Any, origin: str, destination: str, travelers: int) -> dict | None:
    """解析 12306-mcp（JSON 或文本表格）为标准城际铁路费用与车次结构。"""
    trains: list[dict[str, Any]] = []
    seat_priority = ("二等座", "硬座", "一等座", "硬卧", "软卧", "商务座", "无座")

    if isinstance(payload, dict) and isinstance(payload.get("trains"), list):
        for item in payload["trains"]:
            if not isinstance(item, dict):
                continue
            trip = str(item.get("trip") or item.get("train_no") or item.get("station_train_code") or "").strip()
            fare = item.get("one_way_cny") or item.get("price") or item.get("min_price")
            if trip and fare:
                try:
                    fare_f = float(str(fare).replace("¥", "").replace("元", ""))
                except ValueError:
                    continue
                is_hsr = trip[:1].upper() in ("G", "D", "C")
                trains.append(
                    {
                        "trip": trip,
                        "name": str(item.get("name") or trip),
                        "train_type": str(item.get("train_type") or ("高铁/动车" if is_hsr else "火车")),
                        "is_hsr": is_hsr,
                        "departure_station": str(item.get("departure_station") or item.get("from_station") or origin),
                        "departure_time": str(item.get("departure_time") or item.get("start_time") or ""),
                        "arrival_station": str(item.get("arrival_station") or item.get("to_station") or destination),
                        "arrival_time": str(item.get("arrival_time") or item.get("arrive_time") or ""),
                        "duration_min": int(item.get("duration_min") or 0),
                        "one_way_cny": round(fare_f, 1),
                        "spaces": item.get("spaces") or [],
                    }
                )

    raw_text = ""
    if not trains:
        if isinstance(payload, dict) and isinstance(payload.get("text"), str):
            raw_text = payload["text"]
        elif isinstance(payload, str):
            raw_text = payload

    if raw_text:
        matches = list(re.finditer(r"(?<![A-Za-z0-9])([GDZTKCSL]\d{1,4})(?!\d)", raw_text))
        seen_trips: set[str] = set()
        for idx, m in enumerate(matches):
            trip = m.group(1).upper()
            if trip in seen_trips:
                continue
            start = m.start()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw_text)
            block = raw_text[start:end]

            spaces: list[dict[str, Any]] = []
            for sm in re.finditer(
                r"(二等座|硬座|一等座|硬卧|软卧|商务座|特等座|无座)[^0-9¥￥\n]{0,18}(?:¥|￥)?\s*(\d+(?:\.\d+)?)\s*元?",
                block,
            ):
                seat_name = sm.group(1)
                price = float(sm.group(2))
                if 5 <= price <= 10000:
                    spaces.append({"seat": seat_name, "price_cny": round(price, 1)})

            one_way: float | None = None
            for kw in seat_priority:
                hit = next((s["price_cny"] for s in spaces if kw in s["seat"]), None)
                if hit is not None:
                    one_way = hit
                    break
            if one_way is None and spaces:
                one_way = min(s["price_cny"] for s in spaces)
            if one_way is None:
                m_price = re.search(r"(?:¥|￥)\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*元", block)
                if m_price:
                    val = float(m_price.group(1) or m_price.group(2))
                    if 10 <= val <= 10000:
                        one_way = round(val, 1)
            if one_way is None:
                continue

            times = re.findall(r"\b(\d{1,2}:\d{2})\b", block)
            dep_time = times[0] if len(times) >= 1 else ""
            arr_time = times[1] if len(times) >= 2 else ""
            station_hits = re.findall(r"([\u4e00-\u9fa5]{2,8})(?:站)?\s*[\(（]\d{1,2}:\d{2}[\)）]", block)
            dep_station = station_hits[0] if len(station_hits) >= 1 else origin
            arr_station = station_hits[1] if len(station_hits) >= 2 else destination
            dur_min = _parse_duration_min(block, dep_time, arr_time)
            is_hsr = trip[:1] in ("G", "D", "C")
            seen_trips.add(trip)
            trains.append(
                {
                    "trip": trip,
                    "name": trip,
                    "train_type": "高铁/动车" if is_hsr else "火车",
                    "is_hsr": is_hsr,
                    "departure_station": dep_station,
                    "departure_time": dep_time,
                    "arrival_station": arr_station,
                    "arrival_time": arr_time,
                    "duration_min": dur_min,
                    "one_way_cny": one_way,
                    "spaces": spaces[:5],
                }
            )

    if not trains:
        return None
    trains.sort(key=lambda t: (0 if t["is_hsr"] else 1, t["duration_min"] or 999999, t["one_way_cny"]))
    chosen = trains[0]
    one_way = float(chosen["one_way_cny"])
    mode = "高铁" if chosen["is_hsr"] else "火车"
    dep_str = f"{chosen['departure_station']} {chosen['departure_time']}".strip()
    arr_str = f"{chosen['arrival_station']} {chosen['arrival_time']}".strip()
    dur_part = f"，约 {chosen['duration_min']} 分钟" if chosen["duration_min"] else ""
    return {
        "cost": round(one_way * 2 * travelers),
        "one_way_cny": round(one_way, 1),
        "mode": mode,
        "one_way_km": None,
        "travelers": travelers,
        "recommended_train": chosen,
        "trains": trains[:4],
        "source": "mcp_12306",
        "source_label": SOURCE_LABELS["mcp_12306"],
        "note": f"12306 实时车次 {chosen['trip']}（{dep_str}→{arr_str}{dur_part}）单程 ¥{round(one_way, 1)} ×2×{travelers} 人",
        "reference": {"trains": trains[:4], "recommended_train": chosen, "one_way_cny": round(one_way, 1)},
    }


def _railway_12306_mcp(request: dict) -> dict | None:
    """调用外部 RAILWAY_MCP_CMD（默认兼容 npx -y 12306-mcp 或自定义铁路 MCP）。"""
    cmd = _effective_cmd("RAILWAY_MCP_CMD", settings.railway_mcp_cmd)
    if not cmd:
        return None
    origin = str(request.get("origin_city") or "").strip()
    destination = str(request.get("city") or "").strip()
    travelers = max(int(request.get("travelers") or 1), 1)
    timeout = max(settings.mcp_timeout_sec, 12.0)

    tools = mcp_pool.list_tools(cmd, server_name="railway", timeout=timeout)
    tool_names = {str(t.get("name") or "") for t in tools}

    if "get-tickets" in tool_names:
        from_code: str | None = None
        to_code: str | None = None
        if "get-station-code-of-citys" in tool_names:
            code_resp = mcp_pool.call_tool(
                cmd,
                "get-station-code-of-citys",
                {"citys": f"{origin}|{destination}"},
                server_name="railway",
                timeout=timeout,
            )
            from_code, to_code = _parse_12306_station_codes(code_resp, origin, destination)
        if (not from_code or not to_code) and "get-station-code-by-names" in tool_names:
            code_resp = mcp_pool.call_tool(
                cmd,
                "get-station-code-by-names",
                {"stationNames": f"{origin}|{destination}"},
                server_name="railway",
                timeout=timeout,
            )
            f2, t2 = _parse_12306_station_codes(code_resp, origin, destination)
            from_code = from_code or f2
            to_code = to_code or t2

        if not from_code or not to_code:
            return None

        travel_date = _extract_travel_date(request.get("dates"))
        ticket_resp = mcp_pool.call_tool(
            cmd,
            "get-tickets",
            {"date": travel_date, "fromStation": from_code, "toStation": to_code},
            server_name="railway",
            timeout=timeout,
        )
        parsed = _parse_12306_tickets(ticket_resp, origin, destination, travelers)
        if parsed is None:
            # 12306 预售期 15 天，若目标日期超出预售期则回退查明日车次做票价参考
            tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
            if travel_date != tomorrow:
                retry_resp = mcp_pool.call_tool(
                    cmd,
                    "get-tickets",
                    {"date": tomorrow, "fromStation": from_code, "toStation": to_code},
                    server_name="railway",
                    timeout=timeout,
                )
                parsed = _parse_12306_tickets(retry_resp, origin, destination, travelers)
        return parsed

    for candidate in ("query_railway_tickets", "travel_cost"):
        if candidate in tool_names:
            payload = mcp_pool.call_tool(
                cmd,
                candidate,
                _travel_args(request),
                server_name="railway",
                timeout=timeout,
            )
            return _normalize_mcp_travel(payload, request)
    return None


def _normalize_mcp_travel(payload: dict, request: dict) -> dict:
    """将各类交通 MCP 返回（结构化 JSON 或 12306 纯文本）统一规范为标准城际路费结构。"""
    travelers = max(int(request.get("travelers") or 1), 1)
    if isinstance(payload, dict) and set(payload.keys()) == {"text"}:
        parsed_12306 = _parse_12306_tickets(
            payload,
            str(request.get("origin_city") or ""),
            str(request.get("city") or ""),
            travelers,
        )
        if parsed_12306 is not None:
            return parsed_12306

    cost = payload.get("cost") if payload.get("cost") is not None else (
        payload.get("total") if payload.get("total") is not None else payload.get("price")
    )
    if cost is None and payload.get("one_way_cny") is not None:
        cost = float(payload["one_way_cny"]) * 2 * travelers
    if cost is None:
        raise MCPError(f"travel MCP 返回缺少 cost: {payload}")
    distance = payload.get("distance_km") if payload.get("distance_km") is not None else payload.get("one_way_km")
    source = str(payload.get("source") or "mcp")
    source_label = str(payload.get("source_label") or SOURCE_LABELS.get(source) or SOURCE_LABELS["mcp"])
    trains = payload.get("trains") if isinstance(payload.get("trains"), list) else []
    recommended_train = payload.get("recommended_train") or (trains[0] if trains else None)
    one_way_cny = payload.get("one_way_cny")
    if one_way_cny is None and recommended_train and isinstance(recommended_train, dict):
        one_way_cny = recommended_train.get("one_way_cny")
    return {
        "cost": int(round(float(cost))),
        "one_way_cny": round(float(one_way_cny), 1) if one_way_cny is not None else None,
        "mode": str(payload.get("mode") or "外部查询"),
        "one_way_km": round(float(distance), 1) if distance is not None else None,
        "travelers": travelers,
        "recommended_train": recommended_train,
        "trains": trains,
        "source": source,
        "source_label": source_label,
        "note": str(payload.get("note") or "MCP 实时查询"),
        "reference": payload,
    }


def _http_get_json(url: str, params: dict, headers: dict, timeout: float = 5.0) -> dict:
    import requests

    response = requests.get(url, params=params, headers=headers, timeout=timeout)
    response.raise_for_status()
    return response.json()


def _amap_route(request: dict) -> dict | None:
    """调用高德驾车路径规划获取城际实际公路里程，用于 MCP 不可用时的里程折算降级。"""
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
        "one_way_cny": one_way,
        "mode": mode,
        "one_way_km": road_km,
        "travelers": travelers,
        "recommended_train": None,
        "trains": [],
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
    """获取城际往返路费（30m 缓存 + 5 级优雅降级：12306 MCP -> 自定义交通 MCP -> 内置高德铁路 MCP -> 高德里程 -> 球面距离估算）。"""
    origin = str(request.get("origin_city") or "").strip()
    destination = str(request.get("city") or "").strip()
    travelers = max(int(request.get("travelers") or 1), 1)
    if not origin or not destination or origin == destination:
        return {
            "cost": 0,
            "one_way_cny": 0,
            "mode": "未计算",
            "one_way_km": None,
            "travelers": travelers,
            "recommended_train": None,
            "trains": [],
            "source": "estimate",
            "source_label": SOURCE_LABELS["estimate"],
            "note": "未填出发地，不计城际路费" if not origin else "同城，无城际路费",
            "reference": {},
        }
    railway_cmd = _effective_cmd("RAILWAY_MCP_CMD", settings.railway_mcp_cmd)
    travel_cmd = _effective_cmd("TRAVEL_MCP_CMD", settings.travel_mcp_cmd)
    live_cmd = _live_travel_mcp_cmd()
    key = (
        f"travel:{origin}:{destination}:{travelers}:{request.get('dates') or ''}:"
        f"{railway_cmd}:{travel_cmd}:{bool(live_cmd)}"
    )
    cached = _cache_get(key)
    if cached is not None:
        return cached

    if _realtime_enabled() and railway_cmd:
        try:
            rail_result = _railway_12306_mcp(request)
            if rail_result is not None:
                _cache_set(key, rail_result)
                return rail_result
        except Exception as exc:  # noqa: BLE001
            print(f"[provider] railway MCP failed, fallback: {type(exc).__name__}: {exc}", flush=True)

    if _realtime_enabled() and travel_cmd:
        try:
            payload = mcp_pool.call_tool(
                travel_cmd,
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

    if live_cmd:
        try:
            payload = mcp_pool.call_tool(
                live_cmd,
                "query_railway_tickets",
                _travel_args(request),
                server_name="travel_live",
                timeout=settings.mcp_timeout_sec,
            )
            result = _normalize_mcp_travel(payload, request)
            _cache_set(key, result)
            return result
        except Exception as exc:  # noqa: BLE001
            print(f"[provider] live travel MCP failed, fallback: {type(exc).__name__}: {exc}", flush=True)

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
        "one_way_cny": tier["one_way"],
        "mode": tier["mode"],
        "one_way_km": round(distance, 1),
        "travelers": travelers,
        "recommended_train": None,
        "trains": [],
        "source": "estimate",
        "source_label": SOURCE_LABELS["estimate"],
        "note": f"{origin}→{destination} 约 {distance:.0f}km，{tier['mode']}估算",
        "reference": {},
    }
    _cache_set(key, result)
    return result


# ---------------- 市内公交/地铁（高德实时 MCP） ----------------

def get_local_transit(city: str, origin_poi: dict, dest_poi: dict) -> dict | None:
    """查询市内两景点间真实公交/地铁换乘方案与票价；离线或未配置返回 None。"""
    live_cmd = _live_travel_mcp_cmd()
    if not live_cmd or not city:
        return None
    try:
        o_lat = float(origin_poi["lat"])
        o_lon = float(origin_poi["lon"])
        d_lat = float(dest_poi["lat"])
        d_lon = float(dest_poi["lon"])
    except (KeyError, TypeError, ValueError):
        return None

    key = f"transit:{city}:{o_lat:.4f},{o_lon:.4f}->{d_lat:.4f},{d_lon:.4f}"
    cached = _cache_get(key)
    if cached is not None:
        return cached

    args = {
        "city": city,
        "origin_lat": o_lat,
        "origin_lon": o_lon,
        "dest_lat": d_lat,
        "dest_lon": d_lon,
        "origin_name": str(origin_poi.get("name") or "起点"),
        "dest_name": str(dest_poi.get("name") or "终点"),
    }
    try:
        payload = mcp_pool.call_tool(
            live_cmd,
            "query_local_transit",
            args,
            server_name="travel_live",
            timeout=settings.mcp_timeout_sec,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[provider] local transit MCP failed: {type(exc).__name__}: {exc}", flush=True)
        return None

    if not isinstance(payload, dict) or payload.get("ok") is False:
        return None
    _cache_set(key, payload)
    return payload


# ---------------- 景区门票（外部门票 MCP / 高德实时 MCP） ----------------

def _parse_ticket_mcp_payload(payload: Any, spot_names: list[str]) -> list[dict[str, Any]]:
    """兼容结构化 JSON 或纯文本门票 MCP 返回，提取 {name, ticket_cny, open_hours, price_source}。"""
    out: list[dict[str, Any]] = []
    if isinstance(payload, dict) and isinstance(payload.get("tickets"), list):
        for item in payload["tickets"]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("spot_name") or "").strip()
            raw_price = item.get("ticket_cny") if item.get("ticket_cny") is not None else item.get("price")
            if not name or raw_price is None:
                continue
            try:
                price = round(float(str(raw_price).replace("¥", "").replace("元", "")), 1)
            except ValueError:
                continue
            out.append(
                {
                    "name": name,
                    "ticket_cny": max(price, 0.0),
                    "open_hours": str(item.get("open_hours") or ""),
                    "price_source": str(item.get("price_source") or "mcp_ticket"),
                }
            )
        return out

    if isinstance(payload, dict) and isinstance(payload.get("text"), str):
        text = payload["text"]
        for name in spot_names:
            m = re.search(rf"{re.escape(name)}[^\n]{{0,40}}?(?:¥|￥)\s*(\d+(?:\.\d+)?)|{re.escape(name)}[^\n]{{0,40}}?(\d+(?:\.\d+)?)\s*元", text)
            if m:
                val = float(m.group(1) or m.group(2))
                out.append({"name": name, "ticket_cny": round(val, 1), "open_hours": "", "price_source": "mcp_ticket"})
    return out


def get_spot_tickets(city: str, spot_names: list[str]) -> dict | None:
    """批量查询景区实时门票价格（外部门票 MCP -> 内置高德/权威表 MCP -> 百炼联网核价 + 14 天缓存）；离线返回 None。"""
    from app.utils.ticket_pricing import (
        lookup_catalog_ticket,
        lookup_web_cached_ticket,
        ticket_web_search_enabled,
        upsert_db_tickets_batch,
        web_search_spot_tickets,
    )

    if not _realtime_enabled() or not city or not spot_names:
        return None
    cleaned = []
    for name in spot_names:
        s = str(name or "").strip()
        if s and s not in cleaned:
            cleaned.append(s)
    if not cleaned:
        return None
    cleaned = cleaned[:8]

    ticket_cmd = _effective_cmd("TICKET_MCP_CMD", settings.ticket_mcp_cmd)
    live_cmd = _live_travel_mcp_cmd()
    web_search_on = ticket_web_search_enabled()
    if not ticket_cmd and not live_cmd and not web_search_on:
        return None

    key = f"tickets:{city}:{'|'.join(cleaned)}:{ticket_cmd}:{bool(live_cmd)}:{web_search_on}"
    cached = _cache_get(key)
    if cached is not None:
        return cached

    if ticket_cmd:
        try:
            payload = mcp_pool.call_tool(
                ticket_cmd,
                settings.ticket_mcp_tool,
                {"city": city, "spot_names": cleaned},
                server_name="ticket",
                timeout=settings.mcp_timeout_sec,
            )
            items = _parse_ticket_mcp_payload(payload, cleaned)
            if items:
                upsert_db_tickets_batch(
                    city,
                    [
                        {
                            "name": it["name"],
                            "price_cny": it["ticket_cny"],
                            "note": it.get("open_hours") or "",
                            "source": "mcp_ticket",
                        }
                        for it in items
                    ],
                    default_source="mcp_ticket",
                )
                result = {
                    "city": city,
                    "tickets": items,
                    "verified_prices": {it["name"]: it["ticket_cny"] for it in items},
                    "live_hits": len(items),
                    "source": "mcp_ticket",
                    "source_label": SOURCE_LABELS["mcp_ticket"],
                    "note": f"通过外部门票 MCP 获取 {len(items)} 个景区实时票价",
                }
                _cache_set(key, result)
                return result
        except Exception as exc:  # noqa: BLE001
            print(f"[provider] ticket MCP failed, fallback: {type(exc).__name__}: {exc}", flush=True)

    verified: dict[str, float] = {}
    items: list[dict[str, Any]] = []
    amap_hits = 0

    if live_cmd:
        try:
            payload = mcp_pool.call_tool(
                live_cmd,
                "query_spot_tickets",
                {"city": city, "spot_names": cleaned},
                server_name="travel_live",
                timeout=settings.mcp_timeout_sec,
            )
            items = _parse_ticket_mcp_payload(payload, cleaned)
            amap_to_persist: list[dict[str, Any]] = []
            for it in items:
                src = it.get("price_source")
                if src == "amap_business_cost":
                    verified[it["name"]] = it["ticket_cny"]
                    amap_hits += 1
                    amap_to_persist.append(
                        {"name": it["name"], "price_cny": it["ticket_cny"], "note": "高德景区参考价", "source": "amap_cost"}
                    )
                elif src in ("catalog_verified", "web_search_cached", "rule_free"):
                    verified[it["name"]] = it["ticket_cny"]
            if amap_to_persist:
                upsert_db_tickets_batch(city, amap_to_persist, default_source="amap_cost")
        except Exception as exc:  # noqa: BLE001
            print(f"[provider] live ticket MCP failed: {type(exc).__name__}: {exc}", flush=True)

    unresolved_for_web: list[str] = []
    for name in cleaned:
        if name in verified:
            continue
        cat_hit = lookup_catalog_ticket(city, name)
        if cat_hit is not None:
            verified[name] = round(cat_hit[0], 1)
            continue
        web_hit = lookup_web_cached_ticket(city, name)
        if web_hit is not None:
            verified[name] = web_hit[0]
            continue
        unresolved_for_web.append(name)

    web_hits = 0
    if web_search_on and unresolved_for_web:
        web_results = web_search_spot_tickets(city, unresolved_for_web)
        for name, info in web_results.items():
            verified[name] = float(info["price_cny"])
            web_hits += 1

    if not verified and not items:
        return None

    source = "mcp:amap_tickets" if amap_hits else ("web_search_tickets" if web_hits else "poi_catalog")
    source_label = (
        SOURCE_LABELS["mcp:amap_tickets"]
        if amap_hits
        else ("联网核验门票" if web_hits else "权威景区门票库")
    )
    result = {
        "city": city,
        "tickets": items,
        "verified_prices": verified,
        "live_hits": amap_hits + web_hits,
        "source": source,
        "source_label": source_label,
        "note": f"已核验 {len(verified)}/{len(cleaned)} 个景点参考票价",
    }
    _cache_set(key, result)
    return result


# ---------------- 酒店（携程 API / 外部酒店 MCP / 高德实时 MCP / 本地名录） ----------------

def _hotel_nights(request: dict) -> int:
    return max(int(request.get("days") or 1) - 1, 0)


def _hotel_estimate(request: dict) -> dict:
    """离线保底酒店估算：按档次基准价 × 城市物价系数 × 房间数 × 入住晚数计算住宿费用。"""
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
    """从任意嵌套 JSON 或纯文本里提取 {name, price_per_night}，兼容携程/OTA MCP 结构。"""
    results: list[dict] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            price = None
            for key in ("price", "price_per_night", "minPrice", "min_price", "lowestPrice", "amount", "salePrice"):
                if key in node and node[key] not in (None, "", 0, "0"):
                    try:
                        price = float(str(node[key]).replace("¥", "").replace("￥", "").replace(",", ""))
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
    if not results and isinstance(payload, dict) and isinstance(payload.get("text"), str):
        for line in payload["text"].splitlines():
            m = re.search(r"(?:¥|￥)\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*元(?:/晚)?", line)
            if not m:
                continue
            price = float(m.group(1) or m.group(2))
            if 50 <= price <= 20000:
                label = re.sub(r"[¥￥\d\.\s/晚元|:：\-—]+$", "", line[:m.start()]).strip(" -•*1234567890.")
                results.append({"name": label or "酒店", "price_per_night": round(price)})
    return results


def _ctrip_hotel(request: dict) -> dict | None:
    """查询配置的携程/OTA 酒店 HTTP API，从返回报价中取最低单晚价计算住宿总费用。"""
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
            {
                **item,
                "level": level,
                "rooms": rooms,
                "nights": nights,
                "total": item["price_per_night"] * rooms * nights,
                "source": "ctrip_api",
            }
            for item in options[:5]
        ],
        "source": "ctrip_api",
        "source_label": SOURCE_LABELS["ctrip_api"],
        "note": f"携程 API 返回 {len(options)} 条价格，取最低价",
    }


def _hotel_mcp(
    request: dict,
    *,
    cmd: str | list[str] | None = None,
    tool: str | None = None,
    server_name: str = "hotel",
) -> dict | None:
    """通过 MCP 连接池调用外部或内置酒店检索工具，兼容结构化数组与任意嵌套/文本价格提取。"""
    target_cmd = cmd or _effective_cmd("HOTEL_MCP_CMD", settings.hotel_mcp_cmd)
    if not target_cmd:
        return None
    level = clamp_hotel_level(request.get("hotel_level"))
    nights = _hotel_nights(request)
    guests = max(int(request.get("travelers") or 1), 1)
    rooms = math.ceil(guests / 2)
    args = {
        "city": request.get("city"),
        "nights": nights,
        "level": level,
        "guests": guests,
        "checkin": request.get("dates") or "",
        "hotel_name": request.get("hotel_name") or "",
    }
    payload = mcp_pool.call_tool(
        target_cmd,
        tool or settings.hotel_mcp_tool,
        args,
        server_name=server_name,
        timeout=settings.mcp_timeout_sec,
    )
    hotels = payload.get("hotels") or []
    total = payload.get("total")
    price_per_night = payload.get("price_per_night")
    if total is None and hotels:
        first = hotels[0]
        total = first.get("total") or (
            float(first["price_per_night"]) * rooms * nights if first.get("price_per_night") else None
        )
        price_per_night = price_per_night or first.get("price_per_night")
    if total is None:
        extracted = _extract_prices(payload)
        if extracted:
            extracted.sort(key=lambda item: item["price_per_night"])
            chosen = extracted[0]
            price_per_night = chosen["price_per_night"]
            total = price_per_night * rooms * nights
            hotels = [
                {
                    **item,
                    "level": level,
                    "rooms": rooms,
                    "nights": nights,
                    "total": item["price_per_night"] * rooms * nights,
                    "source": "mcp",
                }
                for item in extracted[:5]
            ]
    if total is None:
        raise MCPError(f"hotel MCP 返回缺少价格: {payload}")
    source = str(payload.get("source") or "mcp")
    source_label = str(payload.get("source_label") or SOURCE_LABELS.get(source) or SOURCE_LABELS["mcp"])
    return {
        "level": level,
        "nights": nights,
        "rooms": max(int(payload.get("rooms") or rooms), 1),
        "price_per_night": price_per_night,
        "total": int(round(float(total))),
        "hotel_name": payload.get("hotel_name") or (hotels[0].get("name") if hotels else None),
        "hotel_rating": payload.get("hotel_rating"),
        "hotel_address": payload.get("hotel_address") or "",
        "hotel_tel": payload.get("hotel_tel") or "",
        "hotel_photo": payload.get("hotel_photo") or "",
        "hotel_distance_km": payload.get("hotel_distance_km"),
        "hotels": hotels,
        "source": source,
        "source_label": source_label,
        "note": str(payload.get("note") or "MCP 酒店查询"),
    }


def get_hotel_price(request: dict) -> dict:
    """获取住宿费用（30m 缓存 + 5 级优雅降级：携程 API -> 外部酒店 MCP -> 内置高德酒店 MCP -> 本地酒店名录 -> 档次估算）。"""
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
    hotel_cmd = _effective_cmd("HOTEL_MCP_CMD", settings.hotel_mcp_cmd)
    live_cmd = _live_travel_mcp_cmd()
    key = (
        f"hotel:{request.get('city')}:{request.get('hotel_level')}:{request.get('hotel_name')}:{nights}:"
        f"{request.get('travelers')}:{request.get('dates')}:"
        f"{settings.ctrip_hotel_api_url}:{hotel_cmd}:{bool(live_cmd)}"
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
        if hotel_cmd:
            try:
                result = _hotel_mcp(request, cmd=hotel_cmd, server_name="hotel")
                if result is not None:
                    _cache_set(key, result)
                    return result
            except Exception as exc:  # noqa: BLE001
                print(f"[provider] hotel MCP failed, fallback: {type(exc).__name__}: {exc}", flush=True)
        if live_cmd:
            try:
                result = _hotel_mcp(request, cmd=live_cmd, tool="search_hotels", server_name="travel_live")
                if result is not None:
                    _cache_set(key, result)
                    return result
            except Exception as exc:  # noqa: BLE001
                print(f"[provider] live hotel MCP failed, fallback: {type(exc).__name__}: {exc}", flush=True)

    catalog_result = _hotel_from_catalog(request)
    if catalog_result is not None:
        _cache_set(key, catalog_result)
        return catalog_result

    result = _hotel_estimate(request)
    _cache_set(key, result)
    return result


def provider_status() -> dict:
    """汇总当前所有外部数据提供方开关、已挂载 MCP 池状态与降级链配置（供 /integrations/status 返回）。"""
    from app.utils.ticket_pricing import get_ticket_cache_stats, ticket_web_search_enabled

    railway_cmd = _effective_cmd("RAILWAY_MCP_CMD", settings.railway_mcp_cmd)
    travel_cmd = _effective_cmd("TRAVEL_MCP_CMD", settings.travel_mcp_cmd)
    hotel_cmd = _effective_cmd("HOTEL_MCP_CMD", settings.hotel_mcp_cmd)
    ticket_cmd = _effective_cmd("TICKET_MCP_CMD", settings.ticket_mcp_cmd)
    live_active = bool(_live_travel_mcp_cmd())
    return {
        "realtime": _realtime_enabled(),
        "ctrip_hotel_api": bool(settings.ctrip_hotel_api_url and settings.ctrip_hotel_api_key),
        "railway_mcp": bool(railway_cmd),
        "travel_mcp": bool(travel_cmd),
        "hotel_mcp": bool(hotel_cmd),
        "ticket_mcp": bool(ticket_cmd),
        "ticket_web_search": ticket_web_search_enabled(),
        "ticket_cache": get_ticket_cache_stats(),
        "live_travel_mcp": live_active,
        "use_live_travel_mcp": _use_live_travel_mcp(),
        "travel_tool": settings.travel_mcp_tool,
        "hotel_tool": settings.hotel_mcp_tool,
        "ticket_tool": settings.ticket_mcp_tool,
        "agent_mcp_servers": list(configured_agent_mcp_servers().keys()),
        "mcp_pool": mcp_pool.status(),
        "fallback": "内置高德实时 MCP（铁路/公交地铁/酒店） / 高德路径 / 本地估算",
        "cache_ttl_sec": CACHE_TTL_SEC,
    }
