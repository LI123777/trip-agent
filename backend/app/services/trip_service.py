"""行程服务门面：求解/编排 + 校验 + 保存。"""
from __future__ import annotations

import asyncio
import json
import time

from app.checks.itinerary import run_all
from app.config import settings
from app.db.session import SessionLocal
from app.eval.runner import prices_for
from app.models.db_models import Trip
from app.models.schemas import GenerateResponse, Itinerary, TokenUsage, TravelRequest, Violation
from app.optimizer.cpsat_scheduler import schedule
from app.orchestrator.loop import run_agent
from app.orchestrator.preflight import check_deterministic_preflight, check_hard_conflict
from app.tools.poi_search import load_city_pois, select_candidates

STATUS_MAP = {
    "success": "success",
    "partial": "partial",
    "honest_fail": "honest_fail",
    "silent_fail": "error",
    "error": "error",
}


def _to_violation(item: dict) -> Violation:
    return Violation(
        type=str(item.get("error_type") or item.get("check") or "unknown"),
        severity="high",
        detail=str(item.get("detail") or ""),
    )


def _to_itinerary(itinerary: dict | None, request: TravelRequest, poi_map: dict) -> Itinerary | None:
    """把求解器/LLM 返回的行程规范化为 Pydantic 结构（补 day/ticket/duration/费用明细）。"""
    if not itinerary:
        return None
    from app.utils.cost_model import estimate_cost

    data = json.loads(json.dumps(itinerary))
    data.setdefault("city", request.city)
    for day in data.get("days") or []:
        for spot in day.get("spots") or []:
            spot.setdefault("day", day.get("day"))
            poi = poi_map.get(spot.get("poi_id"), {})
            spot.setdefault("ticket_cny", float(poi.get("ticket_cny") or 0))
            spot.setdefault("duration_min", int(poi.get("duration_min") or 90))
            spot.setdefault("address", poi.get("address") or "")
            spot.setdefault("category", poi.get("category") or "")
            spot.setdefault("rating", poi.get("rating"))
            spot.setdefault("tags", (poi.get("tags") or [])[:4])
            spot.setdefault("photo", poi.get("photo") or "")
            spot.setdefault("photos", [item.get("url") for item in (poi.get("photos") or []) if item.get("url")][:3])
    breakdown = estimate_cost(request.model_dump(), data, poi_map)
    data["budget_breakdown"] = breakdown
    data["total_cost_cny"] = breakdown["total"]
    return Itinerary(**data)


class TripService:
    async def _preflight_fail(self, request: TravelRequest, preflight: dict, started: float) -> GenerateResponse:
        elapsed_ms = int((time.time() - started) * 1000)
        response = GenerateResponse(
            request=request,
            itinerary=None,
            violations=[
                Violation(
                    type=str(preflight.get("error_type") or "preflight"),
                    severity="high",
                    detail=str(preflight.get("detail") or preflight.get("message") or "请求预检未通过"),
                )
            ],
            status="honest_fail",
            token_usage=TokenUsage(),
            cost_cny=0.0,
            duration_ms=elapsed_ms,
            trip_id=0,
            agent_trace=[
                {
                    "step": 0,
                    "node": "preflight",
                    "tool": "preflight",
                    "ok": False,
                    "error_type": str(preflight.get("error_type") or "preflight"),
                    "detail": {"message": preflight.get("message") or preflight.get("detail") or ""},
                    "latency_ms": elapsed_ms,
                    "tokens": {},
                }
            ],
        )
        response.trip_id = await asyncio.to_thread(self._save, request, response)
        return response

    async def generate(self, request: TravelRequest, engine: str = "g3") -> GenerateResponse:
        """engine=g3：CP-SAT 快速构造（默认，零 LLM 成本）；g2/g2c/agent：LLM 编排。"""
        started = time.time()
        request_dict = request.model_dump()

        preflight = await asyncio.to_thread(check_deterministic_preflight, request_dict)
        if preflight is not None:
            return await self._preflight_fail(request, preflight, started)

        if engine in ("g2", "g2c", "agent"):
            conflict = await check_hard_conflict(request_dict)
            if conflict is not None:
                return await self._preflight_fail(request, conflict, started)

        pois = await asyncio.to_thread(load_city_pois, request.city)
        if not pois:
            from app.core.errors import AppError

            raise AppError(404, "NO_POI_DATA", f"缺少 {request.city} 的 POI 数据，先运行 backend/scripts/fetch_pois.py")
        poi_map = {poi["id"]: poi for poi in pois}

        token_usage = TokenUsage()
        cost = 0.0
        infeasible_reason = ""
        trace: list[dict] = []
        if engine == "g3":
            result = await asyncio.to_thread(schedule, request_dict, select_candidates(pois, request_dict, limit=15), poi_map)
            itinerary = result["itinerary"]
            checks = (await asyncio.to_thread(run_all, itinerary, request_dict, poi_map)) if itinerary else []
            status = "success" if checks and all(item["ok"] for item in checks) else ("honest_fail" if not itinerary else "partial")
            if not itinerary:
                infeasible_reason = str(result.get("reason") or "预算/时间等硬约束下无可行行程")
        elif engine == "agent":
            from app.core.errors import AppError
            from app.orchestrator.tool_agent import run_tool_agent

            try:
                agent = await run_tool_agent(request_dict, pois)
            except Exception as exc:  # noqa: BLE001  配置缺失/初始化失败给用户可读错误
                raise AppError(503, "AGENT_UNAVAILABLE", f"Agent 模式暂不可用：{exc}") from exc
            itinerary = agent.get("itinerary")
            checks = agent.get("checks") or []
            usage = agent.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens", 0))
            completion_tokens = int(usage.get("completion_tokens", 0))
            token_usage = TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            )
            input_price, output_price = prices_for(settings.model_name)
            cost = (prompt_tokens / 1_000_000) * input_price + (completion_tokens / 1_000_000) * output_price
            status = STATUS_MAP.get(agent.get("status", "error"), "error")
            trace = agent.get("trace") or []
            infeasible_reason = str(agent.get("error") or "")
        else:
            agent = await run_agent(request_dict, pois, config=engine)
            itinerary = agent.get("itinerary")
            checks = agent.get("checks") or []
            usage = agent.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens", 0))
            completion_tokens = int(usage.get("completion_tokens", 0))
            token_usage = TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            )
            input_price, output_price = prices_for(settings.model_name)
            cost = (prompt_tokens / 1_000_000) * input_price + (completion_tokens / 1_000_000) * output_price
            status = STATUS_MAP.get(agent.get("status", "error"), "error")

        violations = [_to_violation(item) for item in checks if not item["ok"]]
        if not itinerary and not violations:
            violations = [Violation(type="infeasible", severity="high", detail=infeasible_reason or "未产出可行行程")]
            if status == "error":
                status = "honest_fail"
        normalized_itinerary = await asyncio.to_thread(_to_itinerary, itinerary, request, poi_map)
        response = GenerateResponse(
            request=request,
            itinerary=normalized_itinerary,
            violations=violations,
            status=status,
            token_usage=token_usage,
            cost_cny=round(cost, 6),
            duration_ms=int((time.time() - started) * 1000),
            trip_id=0,
            agent_trace=trace,
        )
        response.trip_id = await asyncio.to_thread(self._save, request, response)
        return response

    def _load_trip_record(self, trip_id: int) -> tuple[TravelRequest, dict]:
        from app.core.errors import AppError

        with SessionLocal() as db:
            trip = db.get(Trip, trip_id)
            if trip is None:
                raise AppError(404, "NOT_FOUND", f"trip {trip_id} not found")
            request = TravelRequest(**json.loads(trip.request_json or "{}"))
            current_itinerary = json.loads(trip.itinerary_json or "{}")
            return request, current_itinerary

    async def revise(self, trip_id: int, instruction: str, scope: str = "") -> GenerateResponse:
        """让 Agent 基于当前行程做一次真实修改，返回新行程并保存为新 trip。"""
        from app.core.errors import AppError
        from app.orchestrator.tool_agent import run_tool_agent

        started = time.time()
        request, current_itinerary = await asyncio.to_thread(self._load_trip_record, trip_id)
        request_dict = request.model_dump()

        preflight = await asyncio.to_thread(check_deterministic_preflight, request_dict, instruction)
        if preflight is not None:
            return await self._preflight_fail(request, preflight, started)

        pois = await asyncio.to_thread(load_city_pois, request.city)
        if not pois:
            raise AppError(404, "NO_POI_DATA", f"缺少 {request.city} 的 POI 数据")
        poi_map = {poi["id"]: poi for poi in pois}
        full_instruction = f"只调整{scope}：{instruction}" if scope and scope != "全部行程" else instruction
        try:
            agent = await run_tool_agent(
                request_dict,
                pois,
                current_itinerary=current_itinerary,
                instruction=full_instruction,
            )
        except Exception as exc:  # noqa: BLE001
            raise AppError(503, "AGENT_UNAVAILABLE", f"Agent 调整暂不可用：{exc}") from exc
        itinerary = agent.get("itinerary")
        checks = agent.get("checks") or []
        trace = agent.get("trace") or []
        # 确定性护栏：Agent 修订时若漏天/重复点位，自动补回未修改天并去重，再统一跑校验
        if itinerary:
            current_by_day = {int(day.get("day") or index): day for index, day in enumerate(current_itinerary.get("days") or [], start=1)}
            result_by_day = {int(day.get("day") or index): day for index, day in enumerate(itinerary.get("days") or [], start=1)}
            merged_days = [result_by_day.get(day_no) or current_by_day.get(day_no) for day_no in range(1, request.days + 1)]
            merged_days = [day for day in merged_days if day]
            filled = [day_no for day_no in range(1, request.days + 1) if day_no not in result_by_day and day_no in current_by_day]

            seen_ids: set[str] = set()
            removed_duplicates: list[dict] = []
            for day in merged_days:
                kept = []
                for spot in day.get("spots") or []:
                    poi_id = str(spot.get("poi_id") or "")
                    if poi_id and poi_id in seen_ids:
                        removed_duplicates.append({"day": day.get("day"), "poi_id": poi_id, "name": spot.get("name")})
                        continue
                    if poi_id:
                        seen_ids.add(poi_id)
                    kept.append(spot)
                day["spots"] = kept

            if filled or removed_duplicates:
                itinerary = {**itinerary, "days": merged_days}
                checks = await asyncio.to_thread(run_all, itinerary, request_dict, poi_map)
                trace = trace + [{
                    "step": (trace[-1]["step"] + 1) if trace else 1,
                    "node": "guardrail",
                    "tool": "merge_days",
                    "ok": True,
                    "error_type": "",
                    "detail": {
                        "filled_days": filled,
                        "removed_duplicates": removed_duplicates,
                        "message": "自动补回未修改的天并去除重复点位，重新校验",
                    },
                    "latency_ms": 0,
                    "tokens": {},
                }]
        usage = agent.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens", 0))
        completion_tokens = int(usage.get("completion_tokens", 0))
        input_price, output_price = prices_for(settings.model_name)
        cost = (prompt_tokens / 1_000_000) * input_price + (completion_tokens / 1_000_000) * output_price
        status = "success" if checks and all(item["ok"] for item in checks) else ("partial" if itinerary else "error")
        violations = [_to_violation(item) for item in checks if not item["ok"]]
        if not itinerary and not violations:
            violations = [Violation(type="infeasible", severity="high", detail=str(agent.get("error") or "Agent 未产出可行行程"))]
            if status == "error":
                status = "honest_fail"
        normalized_itinerary = await asyncio.to_thread(_to_itinerary, itinerary, request, poi_map)
        response = GenerateResponse(
            request=request,
            itinerary=normalized_itinerary,
            violations=violations,
            status=status,
            token_usage=TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
            cost_cny=round(cost, 6),
            duration_ms=int((time.time() - started) * 1000),
            trip_id=0,
            agent_trace=trace,
        )
        response.trip_id = await asyncio.to_thread(self._save, request, response)
        return response

    def _get_trip_sync(self, trip_id: int) -> dict:
        with SessionLocal() as db:
            trip = db.get(Trip, trip_id)
            if trip is None:
                from app.core.errors import AppError

                raise AppError(404, "NOT_FOUND", f"trip {trip_id} not found")
            request = json.loads(trip.request_json or "{}")
            itinerary = json.loads(trip.itinerary_json or "{}")
            from app.checks.itinerary import run_all as _run_all
            from app.tools.poi_search import load_city_pois as _load_city_pois

            pois = _load_city_pois(request.get("city", "")) if request.get("city") else []
            poi_map = {poi["id"]: poi for poi in pois}
            for day in itinerary.get("days") or []:
                for spot in day.get("spots") or []:
                    poi = poi_map.get(spot.get("poi_id"), {})
                    spot.setdefault("lat", poi.get("lat"))
                    spot.setdefault("lon", poi.get("lon"))
                    spot.setdefault("address", poi.get("address") or "")
                    spot.setdefault("category", poi.get("category"))
                    spot.setdefault("rating", poi.get("rating"))
                    spot.setdefault("tags", (poi.get("tags") or [])[:4])
                    spot.setdefault("photo", poi.get("photo") or "")
                    spot.setdefault("photos", [item.get("url") for item in (poi.get("photos") or []) if item.get("url")][:3])
            from app.utils.cost_model import estimate_cost

            breakdown = estimate_cost(request, itinerary, poi_map)
            itinerary["budget_breakdown"] = breakdown
            itinerary["total_cost_cny"] = breakdown["total"]
            checks = _run_all(itinerary, request, poi_map) if itinerary.get("days") else []
            return {
                "id": trip.id,
                "request": request,
                "itinerary": itinerary,
                "violations": json.loads(trip.violations_json or "[]"),
                "checks": checks,
                "token_usage": json.loads(trip.token_usage_json or "{}"),
                "status": trip.status,
                "cost_cny": trip.cost_cny,
                "duration_ms": trip.duration_ms,
                "created_at": trip.created_at.isoformat(),
                "agent_trace": json.loads(trip.trace_json or "[]"),
            }

    async def get_trip(self, trip_id: int) -> dict:
        return await asyncio.to_thread(self._get_trip_sync, trip_id)

    def _save(self, request: TravelRequest, response: GenerateResponse) -> int:
        with SessionLocal() as db:
            trip = Trip(
                request_json=request.model_dump_json(),
                itinerary_json=(response.itinerary.model_dump_json() if response.itinerary else "{}"),
                violations_json=json.dumps([item.model_dump() for item in response.violations], ensure_ascii=False),
                token_usage_json=response.token_usage.model_dump_json(),
                status=response.status,
                cost_cny=response.cost_cny,
                duration_ms=response.duration_ms,
                trace_json=json.dumps(response.agent_trace, ensure_ascii=False),
            )
            db.add(trip)
            db.commit()
            db.refresh(trip)
            return trip.id


def get_trip_service() -> TripService:
    return TripService()
