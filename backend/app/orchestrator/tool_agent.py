"""原生工具调用 Agent（支持纯 ReAct `agent` 与神经符号协同 `hybrid` 双模式 + MCP 动态挂载 + SSE 事件回调）。

- mode="agent"：LLM 自主调用 search_pois / get_weather / search_guides / get_hotels，自行编排并 submit_itinerary；
- mode="hybrid"：额外注入 CP-SAT 精确排程工具 `optimize_schedule`，由 LLM 翻译软约束并交给求解器毫秒求解，
  再通过 `submit_itinerary(use_solved=True)` 零抄写幻觉提交；
- 上下文工程：自动压缩修订上下文、注入多轮修订摘要，并在超预算时折叠早期大型 tool observation。
"""
from __future__ import annotations

import asyncio
import json
import math
import re
import time
from typing import Any, Awaitable, Callable

from app.checks.itinerary import run_all
from app.config import settings
from app.integrations.mcp_pool import MCPConnectionPool, configured_agent_mcp_servers, mcp_pool
from app.llm.client import LLMClient, load_prompt
from app.optimizer.cpsat_scheduler import schedule as cpsat_schedule
from app.orchestrator.context import (
    MAX_CONTEXT_CHARS,
    compact_itinerary_for_context,
    format_revision_history,
    trim_agent_messages,
)
from app.tools.poi_search import select_candidates

MAX_STEPS = 8
TOOL_RESULT_LIMIT = 8000

ChatFn = Callable[[list[dict], list[dict]], Awaitable[dict]]
EventCallback = Callable[[dict], Any]

OPTIMIZE_SCHEDULE_TOOL: dict = {
    "type": "function",
    "function": {
        "name": "optimize_schedule",
        "description": (
            "调用 CP-SAT 精确排程求解器（毫秒级）。将用户软约束与候选池转成结构化参数，"
            "在满足全费用预算、营业时间、点间交通与兴趣覆盖下产出最优行程；若无解会返回结构化冲突诊断。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "candidate_poi_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "优先考虑的候选 poi_id 列表，可为空（系统会自动补齐高分候选）",
                },
                "must_visit_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "用户明确指定必去的 poi_id 列表",
                },
                "exclude_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "需要排除的 poi_id 列表（如用户不想去或修订要替换掉的点）",
                },
                "exclude_categories": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": ["attraction", "museum", "park", "food", "art", "night"],
                    },
                    "description": "需要排除的类别（例如雨天排除 park）",
                },
                "earliest_start": {
                    "type": "string",
                    "description": "每日最早出发时间 HH:MM（如不早起传 '10:00' 或 '10:30'，默认 '09:00'）",
                },
                "max_per_day": {
                    "type": "integer",
                    "minimum": 2,
                    "maximum": 4,
                    "description": "每天最多安排几个点（轻松节奏/带老人建议传 2，默认 3）",
                },
                "min_non_food_per_day": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 3,
                    "description": "每天至少安排的非美食景点数；纯美食兴趣可传 0，其余兴趣默认 2",
                },
                "locked_days": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "局部修订时保持原行程不变的天号列表（如只改第1天则传 [2, 3]）",
                },
            },
            "required": [],
        },
    },
}

TOOLS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "search_pois",
            "description": "搜索目的地的候选点位（景点/博物馆/公园/美食/艺术/夜景），返回可用的 poi_id、名称、类别、评分、门票、营业时间、标签。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "名称或标签关键词，可为空"},
                    "category": {
                        "type": "string",
                        "enum": ["attraction", "museum", "park", "food", "art", "night"],
                        "description": "类别，可为空",
                    },
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "查询目的地未来天气，用于安排室内/室外点位。",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string", "description": "城市名，默认当前目的地"}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_guides",
            "description": "检索当地攻略提示（交通、预约、路线、避坑），用于优化行程。",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "检索关键词"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_hotels",
            "description": "查询当前城市和酒店档次的真实酒店选项，返回名称、评分、价格、地址。",
            "parameters": {
                "type": "object",
                "properties": {"level": {"type": "string", "enum": ["经济型", "舒适型", "豪华型"]}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_itinerary",
            "description": "提交完整行程，系统会运行 8 类硬校验；在 hybrid 模式下若已通过 optimize_schedule，可直接传 use_solved=true。",
            "parameters": {
                "type": "object",
                "properties": {
                    "itinerary": {
                        "type": "object",
                        "description": "完整行程对象：{city, days:[{day, spots:[{poi_id,name,start,end}]}]}",
                    },
                    "use_solved": {
                        "type": "boolean",
                        "description": "hybrid 模式下直接提交最近一次 optimize_schedule 产出的可行行程",
                    },
                    "summary_note": {
                        "type": "string",
                        "description": "简短的规划/调整说明（可选）",
                    },
                },
                "required": [],
            },
        },
    },
]


def _compact_poi(poi: dict) -> dict:
    """裁剪 POI 非决策字段（如图片 URL / 经纬度），仅保留供 LLM 筛选与排程的核心属性以节省 Prompt Token。"""
    return {
        "poi_id": poi.get("id"),
        "name": poi.get("name"),
        "category": poi.get("category"),
        "rating": poi.get("rating"),
        "ticket_cny": poi.get("ticket_cny"),
        "duration_min": poi.get("duration_min"),
        "open": poi.get("open"),
        "close": poi.get("close"),
        "address": poi.get("address"),
        "tags": (poi.get("tags") or [])[:5],
    }


def _trace_step(
    step: int,
    node: str,
    tool: str = "",
    ok: bool = True,
    detail: Any = None,
    latency_ms: int = 0,
    tokens: dict | None = None,
    error_type: str = "",
) -> dict:
    """构造统一格式的 Agent 轨迹步骤事件，供 SSE 实时推送、数据库落盘与离线评测复用。"""
    return {
        "step": step,
        "node": node,
        "tool": tool,
        "ok": ok,
        "error_type": error_type,
        "detail": detail if detail is not None else {},
        "latency_ms": latency_ms,
        "tokens": tokens or {},
    }


def _extract_json(text: str) -> dict | None:
    """容错解析模型正文中直接输出的 JSON 对象（先去代码块围栏，再正则兜底提取最外层对象）。"""
    if not text:
        return None
    cleaned = re.sub(r"```(?:json)?", "", text).replace("```", "").strip()
    try:
        payload = json.loads(cleaned)
        if isinstance(payload, dict):
            return payload
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", cleaned, flags=re.S)
    if match:
        try:
            payload = json.loads(match.group(0))
            if isinstance(payload, dict):
                return payload
        except json.JSONDecodeError:
            return None
    return None


class AgentToolbox:
    def __init__(
        self,
        request: dict,
        pois: list[dict],
        *,
        current_itinerary: dict | None = None,
        locked_days: dict[int, list[dict]] | None = None,
        mcp_routing: dict[str, tuple[str, str, tuple[str, ...]]] | None = None,
        pool: MCPConnectionPool | None = None,
    ) -> None:
        self.request = request
        self.pois = pois
        self.poi_map = {poi["id"]: poi for poi in pois}
        self.current_itinerary = current_itinerary
        self.default_locked_days = dict(locked_days or {})
        self.mcp_routing = dict(mcp_routing or {})
        self.pool = pool or mcp_pool
        self.last_itinerary: dict | None = None
        self.last_checks: list[dict] = []
        self.last_solved_itinerary: dict | None = None
        self.last_solved_checks: list[dict] = []
        self.summary_note: str = ""

    async def call(self, name: str, arguments: dict) -> dict:
        """按工具名分发内置工具或动态挂载的 MCP 工具；捕获异常转为 observation 返还给模型自主恢复。"""
        handlers = {
            "search_pois": self._search_pois,
            "get_weather": self._get_weather,
            "search_guides": self._search_guides,
            "get_hotels": self._get_hotels,
            "optimize_schedule": self._optimize_schedule,
            "submit_itinerary": self._submit_itinerary,
        }
        handler = handlers.get(name)
        if handler is None:
            if name in self.mcp_routing:
                return await self._call_mcp_tool(name, arguments)
            return {"ok": False, "error": f"unknown tool: {name}"}
        try:
            result = handler(arguments)
            if hasattr(result, "__await__"):
                result = await result
            return result
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"{name} failed: {exc}"}

    def _search_pois(self, args: dict) -> dict:
        """按类别和关键词过滤城市 POI 库，并按评分降序/名称升序稳定排序返回紧凑候选项。"""
        keyword = str(args.get("keyword") or "").strip().lower()
        category = str(args.get("category") or "").strip()
        try:
            limit = max(1, min(int(args.get("limit") or 10), 20))
        except (TypeError, ValueError):
            limit = 10
        items = self.pois
        if category:
            items = [poi for poi in items if poi.get("category") == category]
        if keyword:
            items = [
                poi
                for poi in items
                if keyword in str(poi.get("name", "")).lower()
                or any(keyword in str(tag).lower() for tag in poi.get("tags") or [])
                or keyword in str(poi.get("address", "")).lower()
            ]
        items = sorted(items, key=lambda poi: (-(poi.get("rating") or 0), poi.get("name") or ""))
        selected = items[:limit]
        return {"ok": True, "count": len(selected), "total": len(items), "pois": [_compact_poi(poi) for poi in selected]}

    async def _get_weather(self, args: dict) -> dict:
        """查询目的地未来 5 天天气预报（供模型判断是否需要触发雨天避开户外约束）。"""
        from app.tools.weather import get_weather

        city = str(args.get("city") or self.request.get("city") or "")
        result = await get_weather(city)
        if not result.ok:
            return {"ok": False, "error": str(result.error or "weather unavailable")}
        days = (result.data or {}).get("days") or []
        compact = [
            {
                "date": day.get("date"),
                "condition": day.get("condition"),
                "temp_min": day.get("temp_min"),
                "temp_max": day.get("temp_max"),
                "precip_probability": day.get("precip_probability"),
            }
            for day in days[:5]
        ]
        return {"ok": True, "city": city, "days": compact}

    async def _search_guides(self, args: dict) -> dict:
        """调用混合 RAG 检索目标城市 Top-3 攻略片段，并将单条正文截断至 500 字符控上下文成本。"""
        from app.rag.retriever import retrieve

        query = str(args.get("query") or self.request.get("city") or "")
        hits = await retrieve(query=query, city=self.request.get("city"), top_k=3)
        return {
            "ok": True,
            "count": len(hits),
            "guides": [
                {
                    "title": (hit.get("metadata") or {}).get("title") or "",
                    "source": (hit.get("metadata") or {}).get("source") or "",
                    "text": str(hit.get("text") or "")[:500],
                }
                for hit in hits
            ],
        }

    async def _get_hotels(self, args: dict) -> dict:
        """按档次与入住晚数/人数在线程池查询候选酒店列表，避免文件/网络 I/O 阻塞协程调度。"""
        from app.hotels.catalog import list_hotels

        level = str(args.get("level") or self.request.get("hotel_level") or "舒适型")
        city = str(self.request.get("city") or "")
        nights = max(int(self.request.get("days") or 1) - 1, 0)
        guests = max(int(self.request.get("travelers") or 1), 1)
        result = await asyncio.to_thread(list_hotels, city, level=level, nights=nights, guests=guests, limit=3)
        options = [
            {
                "name": hotel.get("name"),
                "level": hotel.get("level"),
                "rating": hotel.get("rating"),
                "price_per_night": hotel.get("price_per_night"),
                "distance_km": hotel.get("distance_km"),
                "address": hotel.get("address"),
            }
            for hotel in result.get("hotels") or []
        ]
        return {"ok": True, "city": city, "level": level, "hotels": options, "recommended": (result.get("recommended") or {}).get("name")}

    def _resolve_locked_days(self, args: dict) -> dict[int, list[dict]]:
        """解析局部修订需要保持原样不变的天号映射（优先使用模型显式传入的 locked_days，否则回退默认锁天）。"""
        if "locked_days" in args and isinstance(args.get("locked_days"), list) and self.current_itinerary:
            day_nos = set()
            for item in args["locked_days"]:
                try:
                    day_nos.add(int(item))
                except (TypeError, ValueError):
                    continue
            resolved: dict[int, list[dict]] = {}
            for index, day in enumerate(self.current_itinerary.get("days") or [], start=1):
                if not isinstance(day, dict):
                    continue
                day_no = int(day.get("day") or index)
                if day_no in day_nos:
                    resolved[day_no] = [
                        {
                            "poi_id": spot.get("poi_id"),
                            "name": spot.get("name"),
                            "start": spot.get("start") or "",
                            "end": spot.get("end") or "",
                        }
                        for spot in (day.get("spots") or [])
                        if isinstance(spot, dict) and spot.get("poi_id")
                    ]
            return resolved
        return dict(self.default_locked_days)

    async def _optimize_schedule(self, args: dict) -> dict:
        """神经符号协同核心：把 LLM 翻译出的结构化软约束交给 CP-SAT 求解并返回结果或冲突诊断。"""
        explicit_ids = [str(pid) for pid in (args.get("candidate_poi_ids") or []) if str(pid) in self.poi_map]
        seen: set[str] = set()
        candidate_pool: list[dict] = []
        for pid in explicit_ids:
            if pid not in seen:
                seen.add(pid)
                candidate_pool.append(self.poi_map[pid])
        for poi in select_candidates(self.pois, self.request, limit=25):
            if poi["id"] not in seen:
                seen.add(poi["id"])
                candidate_pool.append(poi)

        locked_days = self._resolve_locked_days(args)
        max_per_day = max(2, min(int(args.get("max_per_day") or 3), 4))
        interests_set = {str(item).strip() for item in (self.request.get("interests") or []) if str(item).strip()}
        raw_non_food = args.get("min_non_food_per_day")
        if interests_set == {"美食"}:
            # 纯美食兴趣需满足 >=60% 美食点位，限制非美食下限避免与 interest_match 数学互斥
            feasible_cap = max(0, max_per_day - math.ceil(0.6 * max_per_day))
            min_non_food = 0 if raw_non_food is None else max(0, min(int(raw_non_food), feasible_cap))
        elif raw_non_food is not None:
            min_non_food = max(0, min(int(raw_non_food), max_per_day))
        elif "美食" in interests_set and max_per_day <= 2:
            # 轻松 2 点/天且含美食兴趣时，保证至少 1 景点 + 1 美食，兼顾兴趣覆盖与体验
            min_non_food = 1
        else:
            min_non_food = min(2, max_per_day)

        solver_options: dict[str, Any] = {
            "must_visit_ids": list(args.get("must_visit_ids") or []),
            "exclude_ids": list(args.get("exclude_ids") or []),
            "exclude_categories": list(args.get("exclude_categories") or []),
            "earliest_start": args.get("earliest_start") or "09:00",
            "max_per_day": max_per_day,
            "min_non_food_per_day": min_non_food,
            "locked_days": locked_days,
        }
        solved = await asyncio.to_thread(
            cpsat_schedule,
            self.request,
            candidate_pool,
            self.poi_map,
            solver_options=solver_options,
        )
        itinerary = solved.get("itinerary")
        if not itinerary:
            return {
                "ok": False,
                "stage": "solver_infeasible",
                "solve_ms": solved.get("solve_ms", 0),
                "reason": solved.get("reason") or "CP-SAT 无可行解",
                "diagnosis": solved.get("diagnosis") or {},
            }

        checks = await asyncio.to_thread(run_all, itinerary, self.request, self.poi_map)
        failed = [item for item in checks if not item.get("ok")]
        self.last_solved_itinerary = itinerary
        self.last_solved_checks = checks
        self.last_itinerary = itinerary
        self.last_checks = checks
        return {
            "ok": not failed,
            "stage": "solved" if not failed else "checks",
            "solve_ms": solved.get("solve_ms", 0),
            "checks_passed": sum(1 for item in checks if item.get("ok")),
            "checks_total": len(checks),
            "itinerary": compact_itinerary_for_context(itinerary),
            "violations": [
                {"check": item.get("check"), "error_type": item.get("error_type"), "detail": item.get("detail")}
                for item in failed
            ],
            "hint": "校验已通过，可直接调用 submit_itinerary({'use_solved': true}) 完成提交。" if not failed else "请根据 violations 调整约束后重试。",
        }

    async def _call_mcp_tool(self, namespaced_name: str, arguments: dict) -> dict:
        """路由调用动态发现的外部 MCP 工具；发生超时或熔断时返回 degraded=True 供模型降级处理。"""
        server_name, orig_name, command = self.mcp_routing[namespaced_name]
        try:
            payload = await asyncio.to_thread(
                self.pool.call_tool,
                command,
                orig_name,
                arguments,
                server_name=server_name,
                timeout=settings.mcp_timeout_sec,
            )
            return {"ok": True, "server": server_name, "tool": orig_name, "result": payload}
        except Exception as exc:  # noqa: BLE001  外部 MCP 故障/熔断时降级给 Agent 观察
            return {
                "ok": False,
                "degraded": True,
                "server": server_name,
                "tool": orig_name,
                "error": str(exc),
            }

    async def _submit_itinerary(self, args: dict) -> dict:
        """行程最终提交门禁：支持 use_solved 零抄写复用 CP-SAT 解，经结构校验与 8 类硬断言全通过后才放行。"""
        if args.get("summary_note"):
            self.summary_note = str(args.get("summary_note") or "").strip()[:500]

        itinerary = args.get("itinerary")
        if itinerary is None and args.get("use_solved") and self.last_solved_itinerary is not None:
            itinerary = json.loads(json.dumps(self.last_solved_itinerary))
        if isinstance(itinerary, str):
            try:
                itinerary = json.loads(itinerary)
            except json.JSONDecodeError:
                return {"ok": False, "stage": "schema", "error": "itinerary 不是合法 JSON"}
        if not isinstance(itinerary, dict):
            return {"ok": False, "stage": "schema", "error": "itinerary 必须是对象（或先调用 optimize_schedule 后传 use_solved=true）"}

        data = json.loads(json.dumps(itinerary))
        data["city"] = data.get("city") or self.request.get("city")
        days = data.get("days")
        if not isinstance(days, list) or not days:
            return {"ok": False, "stage": "schema", "error": "days 不能为空"}

        issues: list[dict] = []
        for index, day in enumerate(days, start=1):
            if not isinstance(day, dict):
                issues.append({"check": "schema", "error_type": "schema", "detail": f"day {index} 不是对象"})
                continue
            day["day"] = int(day.get("day") or index)
            spots = day.get("spots")
            if not isinstance(spots, list) or len(spots) < 2:
                issues.append({"check": "daily_spots", "error_type": "daily_spots", "detail": f"第{day['day']}天至少 2 个点位"})
                spots = spots if isinstance(spots, list) else []
            for spot in spots:
                if not isinstance(spot, dict):
                    issues.append({"check": "schema", "error_type": "schema", "detail": "spot 不是对象"})
                    continue
                poi = self.poi_map.get(str(spot.get("poi_id") or ""))
                if poi is None:
                    issues.append({"check": "poi_exists", "error_type": "poi_not_found", "detail": str(spot.get("poi_id"))})
                    continue
                spot["poi_id"] = poi["id"]
                spot["name"] = spot.get("name") or poi.get("name")
                spot["day"] = day["day"]
                spot["start"] = str(spot.get("start") or "09:00")
                spot["end"] = str(spot.get("end") or "10:30")
            day["spots"] = spots
            attractions = [
                spot
                for spot in spots
                if isinstance(spot, dict) and (self.poi_map.get(str(spot.get("poi_id") or "")) or {}).get("category") != "food"
            ]
            interests_set = {str(item).strip() for item in (self.request.get("interests") or []) if str(item).strip()}
            if interests_set == {"美食"}:
                required_attractions = 0
            elif "美食" in interests_set and len(spots) <= 2:
                required_attractions = 1
            else:
                required_attractions = 2
            if len(attractions) < required_attractions:
                issues.append(
                    {
                        "check": "daily_attractions",
                        "error_type": "daily_attractions",
                        "detail": f"第{day['day']}天至少安排 {required_attractions} 个非美食景点（当前 {len(attractions)} 个）",
                    }
                )

        if issues:
            return {"ok": False, "stage": "schema", "violations": issues}

        checks = await asyncio.to_thread(run_all, data, self.request, self.poi_map)
        self.last_itinerary = data
        self.last_checks = checks
        failed = [item for item in checks if not item.get("ok")]
        if failed:
            return {
                "ok": False,
                "stage": "checks",
                "checks": checks,
                "violations": [
                    {
                        "check": item.get("check"),
                        "error_type": item.get("error_type"),
                        "detail": item.get("detail"),
                    }
                    for item in failed
                ],
            }
        return {"ok": True, "stage": "validated", "itinerary": data, "checks": checks}


def default_tool_chat(llm: LLMClient | None = None) -> ChatFn:
    """构造默认的 OpenAI 兼容工具调用回调，便于单测和评测 Runner 注入 Mock 或缓存包装器。"""
    client = llm or LLMClient()

    async def _chat(messages: list[dict], tools: list[dict]) -> dict:
        return await client.chat_tools(messages=messages, tools=tools)

    return _chat


def _build_user_message(
    request: dict,
    current_itinerary: dict | None,
    instruction: str,
    *,
    mode: str = "agent",
    revision_history: list[dict] | None = None,
    locked_days: dict[int, list[dict]] | None = None,
) -> str:
    """组装首轮用户消息：拼装旅行需求、压缩后的原行程、锁定天提示、历史修订摘要与本次指令。"""
    parts = [
        "旅行需求：",
        json.dumps(request, ensure_ascii=False),
        "",
    ]
    if current_itinerary:
        days_count = len(request.get("days") or []) if isinstance(request.get("days"), list) else request.get("days")
        compact = compact_itinerary_for_context(current_itinerary)
        parts.extend(
            [
                f"当前行程（共 {days_count} 天，修订时必须保持全部 {days_count} 天；只改用户指定范围，其他天保留原点位）：",
                json.dumps(compact, ensure_ascii=False)[:4000],
                "",
            ]
        )
        if locked_days:
            parts.append(f"系统已默认锁定未修改天：{sorted(locked_days.keys())}（调用 optimize_schedule 时会自动保留）。")
            parts.append("")
    history_text = format_revision_history(revision_history or [])
    if history_text:
        parts.extend(["同会话历史修订记录（请避免改回用户之前明确删除的点位）：", history_text, ""])
    if instruction:
        parts.extend(["用户修改要求：", instruction, ""])
    if mode == "hybrid":
        parts.append("请先调用检索工具了解 POI/天气/攻略，再调用 optimize_schedule 求解精确排程，最后调用 submit_itinerary。")
    else:
        parts.append("现在开始规划。先调用工具获取信息，最后必须调用 submit_itinerary。")
    return "\n".join(parts)


async def _emit(on_event: EventCallback | None, event: dict) -> None:
    """安全触发同步或异步流式事件回调，屏蔽推送异常以免干扰 Agent 主流程。"""
    if on_event is None:
        return
    try:
        outcome = on_event(event)
        if hasattr(outcome, "__await__"):
            await outcome
    except Exception:  # noqa: BLE001  流式通知异常不影响主逻辑
        pass


async def run_tool_agent(
    request: dict,
    pois: list[dict],
    *,
    mode: str = "agent",
    max_steps: int = MAX_STEPS,
    chat_fn: ChatFn | None = None,
    current_itinerary: dict | None = None,
    instruction: str = "",
    revision_history: list[dict] | None = None,
    locked_days: dict[int, list[dict]] | None = None,
    on_event: EventCallback | None = None,
    mcp_servers: dict[str, str | list[str]] | None = None,
    mcp_pool_override: MCPConnectionPool | None = None,
    max_context_chars: int = MAX_CONTEXT_CHARS,
) -> dict:
    """运行 function calling Agent（agent / hybrid），返回 itinerary/checks/usage/trace/status。"""
    if hasattr(request, "model_dump"):
        request = request.model_dump()
    else:
        request = dict(request)
    chat = chat_fn or default_tool_chat()
    pool = mcp_pool_override or mcp_pool

    # 动态发现已配置的外部 MCP 工具（默认关闭，不拖慢离线/单测）
    servers_cfg = configured_agent_mcp_servers() if mcp_servers is None else mcp_servers
    mcp_tool_schemas: list[dict] = []
    mcp_routing: dict[str, tuple[str, str, tuple[str, ...]]] = {}
    trace: list[dict] = []
    if servers_cfg:
        started_mcp = time.time()
        mcp_tool_schemas, mcp_routing = await asyncio.to_thread(
            pool.discover_openai_tools,
            servers_cfg,
            timeout=settings.mcp_timeout_sec,
        )
        if mcp_tool_schemas:
            step_evt = _trace_step(
                0,
                "mcp_discover",
                tool="mcp_pool",
                ok=True,
                detail={"tools": [item["function"]["name"] for item in mcp_tool_schemas]},
                latency_ms=int((time.time() - started_mcp) * 1000),
            )
            trace.append(step_evt)
            await _emit(on_event, {"event": "step", "data": step_evt})

    active_tools = list(TOOLS)
    if mode == "hybrid":
        active_tools = [*TOOLS[:-1], OPTIMIZE_SCHEDULE_TOOL, TOOLS[-1]]
    if mcp_tool_schemas:
        active_tools = [*active_tools, *mcp_tool_schemas]

    toolbox = AgentToolbox(
        request,
        pois,
        current_itinerary=current_itinerary,
        locked_days=locked_days,
        mcp_routing=mcp_routing,
        pool=pool,
    )

    system = load_prompt("hybrid_planner" if mode == "hybrid" else "agent_planner")
    messages: list[dict] = [
        {"role": "system", "content": system},
        {
            "role": "user",
            "content": _build_user_message(
                request,
                current_itinerary,
                instruction,
                mode=mode,
                revision_history=revision_history,
                locked_days=locked_days,
            ),
        },
    ]
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0, "calls": 0, "cache_hits": 0}
    best_itinerary: dict | None = None
    best_checks: list[dict] = []

    for step in range(1, max_steps + 1):
        messages, trim_stats = trim_agent_messages(messages, max_chars=max_context_chars)
        if trim_stats.get("trimmed"):
            trim_step = _trace_step(step, "context_trim", tool="context", ok=True, detail=trim_stats)
            trace.append(trim_step)
            await _emit(on_event, {"event": "step", "data": trim_step})

        try:
            response = await chat(messages, active_tools)
        except Exception as exc:  # noqa: BLE001
            err_step = _trace_step(step, "error", error_type="llm_error", ok=False, detail={"error": str(exc)})
            trace.append(err_step)
            await _emit(on_event, {"event": "step", "data": err_step})
            return {
                "itinerary": best_itinerary,
                "checks": best_checks,
                "status": "partial" if best_itinerary else "error",
                "usage": usage,
                "trace": trace,
                "error": f"agent llm failed: {exc}",
            }

        usage["prompt_tokens"] += int(response.get("prompt_tokens", 0) or 0)
        usage["completion_tokens"] += int(response.get("completion_tokens", 0) or 0)
        usage["latency_ms"] += int(response.get("latency_ms", 0) or 0)
        usage["calls"] += 1
        calls = response.get("tool_calls") or []
        plan_step = _trace_step(
            step,
            "plan",
            tool="llm",
            ok=True,
            detail={"tool_calls": [call.get("name") for call in calls], "mode": mode},
            latency_ms=int(response.get("latency_ms", 0) or 0),
            tokens={
                "prompt": int(response.get("prompt_tokens", 0) or 0),
                "completion": int(response.get("completion_tokens", 0) or 0),
            },
        )
        trace.append(plan_step)
        await _emit(on_event, {"event": "step", "data": plan_step})

        if not calls:
            itinerary = _extract_json(str(response.get("content") or ""))
            if itinerary is not None:
                calls = [{"id": f"fallback-{step}", "name": "submit_itinerary", "arguments": json.dumps({"itinerary": itinerary}, ensure_ascii=False)}]
            elif mode == "hybrid" and toolbox.last_solved_itinerary is not None:
                calls = [{"id": f"fallback-solved-{step}", "name": "submit_itinerary", "arguments": json.dumps({"use_solved": True}, ensure_ascii=False)}]
            else:
                messages.append({"role": "assistant", "content": response.get("content") or ""})
                messages.append({"role": "user", "content": "不要只输出文字；请调用工具，完成后必须调用 submit_itinerary。"})
                continue

        tool_calls_payload = []
        parsed_calls: list[tuple[str, str, dict]] = []
        for call in calls:
            arguments = call.get("arguments") or "{}"
            try:
                parsed_args = json.loads(arguments) if isinstance(arguments, str) else (arguments or {})
            except json.JSONDecodeError:
                parsed_args = {}
            if call.get("name") == "submit_itinerary" and parsed_args.get("itinerary") is None and parsed_args.get("days"):
                parsed_args = {"itinerary": parsed_args}
            call_id = call.get("id") or f"call-{step}-{len(tool_calls_payload)}"
            tool_calls_payload.append(
                {
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": call.get("name") or "",
                        "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False),
                    },
                }
            )
            parsed_calls.append((call_id, str(call.get("name") or ""), parsed_args))

        # OpenAI 协议要求 assistant(tool_calls) 在 tool 结果之前；DeepSeek thinking 模式还要求回传 reasoning_content
        assistant_msg: dict[str, Any] = {
            "role": "assistant",
            "content": response.get("content") or "",
            "tool_calls": tool_calls_payload,
        }
        if response.get("reasoning_content") is not None:
            assistant_msg["reasoning_content"] = response["reasoning_content"]
        messages.append(assistant_msg)

        async def _run_one(name: str, args: dict) -> tuple[dict, int]:
            started = time.time()
            outcome = await toolbox.call(name, args)
            return outcome, int((time.time() - started) * 1000)

        results_by_idx: dict[int, tuple[dict, int]] = {}
        sequential_tools = {"optimize_schedule", "submit_itinerary"}
        readonly_indices = [idx for idx, (_, name, _) in enumerate(parsed_calls) if name not in sequential_tools]
        solver_indices = [idx for idx, (_, name, _) in enumerate(parsed_calls) if name == "optimize_schedule"]
        submit_indices = [idx for idx, (_, name, _) in enumerate(parsed_calls) if name == "submit_itinerary"]

        if readonly_indices:
            readonly_outputs = await asyncio.gather(
                *(_run_one(parsed_calls[idx][1], parsed_calls[idx][2]) for idx in readonly_indices)
            )
            for idx, outcome in zip(readonly_indices, readonly_outputs):
                results_by_idx[idx] = outcome

        for idx in solver_indices + submit_indices:
            _, name, args = parsed_calls[idx]
            results_by_idx[idx] = await _run_one(name, args)

        submitted_success: dict | None = None
        for idx, (call_id, tool_name, parsed_args) in enumerate(parsed_calls):
            result, latency = results_by_idx[idx]
            if tool_name == "submit_itinerary" and result.get("itinerary"):
                best_itinerary = result["itinerary"]
                best_checks = result.get("checks") or []
            elif toolbox.last_itinerary is not None:
                best_itinerary = toolbox.last_itinerary
                best_checks = toolbox.last_checks
            tool_step = _trace_step(
                step,
                "tool",
                tool=tool_name,
                ok=bool(result.get("ok")),
                detail=_tool_detail(tool_name, parsed_args, result),
                latency_ms=latency,
                error_type=str(result.get("stage") or ("mcp_degraded" if result.get("degraded") else ""))
                if not result.get("ok")
                else "",
            )
            trace.append(tool_step)
            await _emit(on_event, {"event": "step", "data": tool_step})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "name": tool_name,
                    "content": json.dumps(result, ensure_ascii=False)[:TOOL_RESULT_LIMIT],
                }
            )
            if tool_name == "submit_itinerary" and result.get("ok") and submitted_success is None:
                submitted_success = result

        if submitted_success is not None:
            return {
                "itinerary": submitted_success["itinerary"],
                "checks": submitted_success.get("checks") or [],
                "status": "success",
                "usage": usage,
                "trace": trace,
                "summary_note": toolbox.summary_note,
                "tool_calls": sum(1 for item in trace if item.get("node") == "tool"),
            }

    max_step_evt = _trace_step(
        max_steps + 1,
        "max_steps",
        tool="submit_itinerary",
        ok=False,
        error_type="max_steps",
        detail={"message": "达到最大步数仍未提交有效行程"},
    )
    trace.append(max_step_evt)
    await _emit(on_event, {"event": "step", "data": max_step_evt})
    return {
        "itinerary": best_itinerary,
        "checks": best_checks,
        "status": "partial" if best_itinerary else "error",
        "usage": usage,
        "trace": trace,
        "summary_note": toolbox.summary_note,
        "error": "达到最大步数仍未提交有效行程",
    }


def _tool_detail(tool_name: str, args: dict, result: dict) -> dict:
    """按工具类型提取面向轨迹面板与 SSE 的精简摘要字段，避免整段工具 JSON 膨胀事件流。"""
    if tool_name == "search_pois":
        return {
            "keyword": args.get("keyword", ""),
            "category": args.get("category", ""),
            "count": result.get("count"),
            "names": [poi.get("name") for poi in (result.get("pois") or [])][:5],
        }
    if tool_name == "get_weather":
        return {"city": result.get("city") or args.get("city"), "ok": result.get("ok"), "days": len(result.get("days") or [])}
    if tool_name == "search_guides":
        return {"query": args.get("query", ""), "count": result.get("count")}
    if tool_name == "get_hotels":
        return {"level": result.get("level"), "hotels": [hotel.get("name") for hotel in (result.get("hotels") or [])]}
    if tool_name == "optimize_schedule":
        return {
            "ok": result.get("ok"),
            "solve_ms": result.get("solve_ms"),
            "earliest_start": args.get("earliest_start") or "09:00",
            "must_visit_count": len(args.get("must_visit_ids") or []),
            "exclude_count": len(args.get("exclude_ids") or []),
            "checks_passed": result.get("checks_passed"),
            "checks_total": result.get("checks_total"),
            "diagnosis": result.get("diagnosis"),
        }
    if tool_name == "submit_itinerary":
        return {
            "ok": result.get("ok"),
            "use_solved": bool(args.get("use_solved")),
            "stage": result.get("stage"),
            "violations": [
                {"check": item.get("check"), "detail": item.get("detail")}
                for item in (result.get("violations") or [])[:6]
            ],
        }
    if tool_name.startswith("mcp__"):
        return {
            "ok": result.get("ok"),
            "degraded": bool(result.get("degraded")),
            "server": result.get("server"),
            "tool": result.get("tool"),
            "error": result.get("error", ""),
        }
    return {"ok": result.get("ok")}
