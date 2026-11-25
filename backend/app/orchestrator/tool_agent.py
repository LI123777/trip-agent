"""原生工具调用 Agent：LLM 自主选工具 -> 观察 -> 提交校验 -> 修复 -> 完成。

与 g2 手写状态机不同：G2 的工具结果由流程预先塞给模型，本模块让 LLM 通过
OpenAI function calling 自己决定调用 search_pois / get_weather / search_guides /
get_hotels，最后调用 submit_itinerary，由硬校验器返回 violations 驱动下一轮修复。
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any, Awaitable, Callable

from app.checks.itinerary import run_all
from app.llm.client import LLMClient, load_prompt

MAX_STEPS = 8
TOOL_RESULT_LIMIT = 8000

ChatFn = Callable[[list[dict], list[dict]], Awaitable[dict]]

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
            "description": "提交完整行程，系统会运行 8 类硬校验；校验不通过会返回 violations，请据此修复后再次提交。",
            "parameters": {
                "type": "object",
                "properties": {
                    "itinerary": {
                        "type": "object",
                        "description": "完整行程对象：{city, days:[{day, spots:[{poi_id,name,start,end}]}]}",
                    }
                },
                "required": ["itinerary"],
            },
        },
    },
]


def _compact_poi(poi: dict) -> dict:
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


def _trace_step(step: int, node: str, tool: str = "", ok: bool = True, detail: Any = None,
                latency_ms: int = 0, tokens: dict | None = None, error_type: str = "") -> dict:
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
    def __init__(self, request: dict, pois: list[dict], current_itinerary: dict | None = None) -> None:
        self.request = request
        self.pois = pois
        self.poi_map = {poi["id"]: poi for poi in pois}
        self.current_itinerary = current_itinerary
        self.last_itinerary: dict | None = None
        self.last_checks: list[dict] = []

    async def call(self, name: str, arguments: dict) -> dict:
        handlers = {
            "search_pois": self._search_pois,
            "get_weather": self._get_weather,
            "search_guides": self._search_guides,
            "get_hotels": self._get_hotels,
            "submit_itinerary": self._submit_itinerary,
        }
        handler = handlers.get(name)
        if handler is None:
            return {"ok": False, "error": f"unknown tool: {name}"}
        try:
            result = handler(arguments)
            if hasattr(result, "__await__"):
                result = await result
            return result
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"{name} failed: {exc}"}

    def _search_pois(self, args: dict) -> dict:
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

    def _get_hotels(self, args: dict) -> dict:
        from app.hotels.catalog import list_hotels

        level = str(args.get("level") or self.request.get("hotel_level") or "舒适型")
        city = str(self.request.get("city") or "")
        nights = max(int(self.request.get("days") or 1) - 1, 0)
        guests = max(int(self.request.get("travelers") or 1), 1)
        result = list_hotels(city, level=level, nights=nights, guests=guests, limit=3)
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

    async def _submit_itinerary(self, args: dict) -> dict:
        itinerary = args.get("itinerary")
        if isinstance(itinerary, str):
            try:
                itinerary = json.loads(itinerary)
            except json.JSONDecodeError:
                return {"ok": False, "stage": "schema", "error": "itinerary 不是合法 JSON"}
        if not isinstance(itinerary, dict):
            return {"ok": False, "stage": "schema", "error": "itinerary 必须是对象"}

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
            if len(attractions) < 2:
                issues.append(
                    {
                        "check": "daily_attractions",
                        "error_type": "daily_attractions",
                        "detail": f"第{day['day']}天至少安排 2 个非美食景点（美食只作为餐饮推荐）",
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
    client = llm or LLMClient()

    async def _chat(messages: list[dict], tools: list[dict]) -> dict:
        return await client.chat_tools(messages=messages, tools=tools)

    return _chat


def _build_user_message(request: dict, current_itinerary: dict | None, instruction: str) -> str:
    import json as _json

    parts = [
        "旅行需求：",
        _json.dumps(request, ensure_ascii=False),
        "",
    ]
    if current_itinerary:
        days_count = len(request.get("days") or []) if isinstance(request.get("days"), list) else request.get("days")
        parts.extend(
            [
                f"当前行程（共 {days_count} 天，修订时必须提交全部 {days_count} 天；只改用户指定范围，其他天保留原点位）：",
                _json.dumps(current_itinerary, ensure_ascii=False)[:6000],
                "",
            ]
        )
    if instruction:
        parts.extend(["用户修改要求：", instruction, ""])
    parts.append("现在开始规划。先调用工具获取信息，最后必须调用 submit_itinerary。")
    return "\n".join(parts)


async def run_tool_agent(
    request: dict,
    pois: list[dict],
    *,
    max_steps: int = MAX_STEPS,
    chat_fn: ChatFn | None = None,
    current_itinerary: dict | None = None,
    instruction: str = "",
) -> dict:
    """运行 function calling Agent，返回 itinerary/checks/usage/trace/status。"""
    if hasattr(request, "model_dump"):
        request = request.model_dump()
    else:
        request = dict(request)
    chat = chat_fn or default_tool_chat()
    toolbox = AgentToolbox(request, pois, current_itinerary=current_itinerary)

    system = load_prompt("agent_planner")
    messages: list[dict] = [
        {"role": "system", "content": system},
        {"role": "user", "content": _build_user_message(request, current_itinerary, instruction)},
    ]
    trace: list[dict] = []
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0, "calls": 0, "cache_hits": 0}
    best_itinerary: dict | None = None
    best_checks: list[dict] = []

    for step in range(1, max_steps + 1):
        try:
            response = await chat(messages, TOOLS)
        except Exception as exc:  # noqa: BLE001
            trace.append(_trace_step(step, "error", error_type="llm_error", ok=False, detail={"error": str(exc)}))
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
        trace.append(
            _trace_step(
                step,
                "plan",
                tool="llm",
                ok=True,
                detail={"tool_calls": [call.get("name") for call in calls]},
                latency_ms=int(response.get("latency_ms", 0) or 0),
                tokens={"prompt": int(response.get("prompt_tokens", 0) or 0),
                        "completion": int(response.get("completion_tokens", 0) or 0)},
            )
        )

        if not calls:
            itinerary = _extract_json(str(response.get("content") or ""))
            if itinerary is not None:
                calls = [{"id": f"fallback-{step}", "name": "submit_itinerary", "arguments": json.dumps({"itinerary": itinerary}, ensure_ascii=False)}]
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

        # OpenAI 协议要求 assistant(tool_calls) 在 tool 结果之前
        messages.append({"role": "assistant", "content": response.get("content") or "", "tool_calls": tool_calls_payload})

        async def _run_one(name: str, args: dict) -> tuple[dict, int]:
            started = time.time()
            outcome = await toolbox.call(name, args)
            return outcome, int((time.time() - started) * 1000)

        results_by_idx: dict[int, tuple[dict, int]] = {}
        readonly_indices = [idx for idx, (_, name, _) in enumerate(parsed_calls) if name != "submit_itinerary"]
        submit_indices = [idx for idx, (_, name, _) in enumerate(parsed_calls) if name == "submit_itinerary"]

        if readonly_indices:
            readonly_outputs = await asyncio.gather(
                *(_run_one(parsed_calls[idx][1], parsed_calls[idx][2]) for idx in readonly_indices)
            )
            for idx, outcome in zip(readonly_indices, readonly_outputs):
                results_by_idx[idx] = outcome

        for idx in submit_indices:
            _, name, args = parsed_calls[idx]
            results_by_idx[idx] = await _run_one(name, args)

        submitted_success: dict | None = None
        for idx, (call_id, tool_name, parsed_args) in enumerate(parsed_calls):
            result, latency = results_by_idx[idx]
            if result.get("itinerary"):
                best_itinerary = result["itinerary"]
                best_checks = result.get("checks") or []
            elif toolbox.last_itinerary is not None:
                best_itinerary = toolbox.last_itinerary
                best_checks = toolbox.last_checks
            trace.append(
                _trace_step(
                    step,
                    "tool",
                    tool=tool_name,
                    ok=bool(result.get("ok")),
                    detail=_tool_detail(tool_name, parsed_args, result),
                    latency_ms=latency,
                    error_type=str(result.get("stage") or "") if not result.get("ok") else "",
                )
            )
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
                "tool_calls": sum(1 for item in trace if item.get("node") == "tool"),
            }

    trace.append(_trace_step(max_steps + 1, "max_steps", tool="submit_itinerary", ok=False, error_type="max_steps",
                             detail={"message": "达到最大步数仍未提交有效行程"}))
    return {
        "itinerary": best_itinerary,
        "checks": best_checks,
        "status": "partial" if best_itinerary else "error",
        "usage": usage,
        "trace": trace,
        "error": "达到最大步数仍未提交有效行程",
    }


def _tool_detail(tool_name: str, args: dict, result: dict) -> dict:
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
    if tool_name == "submit_itinerary":
        return {
            "ok": result.get("ok"),
            "stage": result.get("stage"),
            "violations": [
                {"check": item.get("check"), "detail": item.get("detail")}
                for item in (result.get("violations") or [])[:6]
            ],
        }
    return {"ok": result.get("ok")}
