"""行程服务门面：求解/神经符号编排 + 校验 + 会话血缘 Diff + 流式事件推送。"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any, Callable

from sqlalchemy import select

from app.checks.itinerary import run_all
from app.config import settings
from app.core.telemetry import UsageTracker, track_usage
from app.db.session import SessionLocal
from app.eval.runner import prices_for
from app.models.db_models import Trip
from app.models.schemas import GenerateResponse, Itinerary, StageUsage, TokenUsage, TravelRequest, Violation
from app.optimizer.cpsat_scheduler import schedule
from app.orchestrator.context import compute_itinerary_diff, locked_days_from_scope
from app.orchestrator.loop import run_agent
from app.orchestrator.preflight import check_deterministic_preflight, check_hard_conflict
from app.poi_catalog import resolve_destination
from app.tools.poi_search import load_city_pois, select_candidates

EventCallback = Callable[[dict], Any]

STATUS_MAP = {
    "success": "success",
    "partial": "partial",
    "honest_fail": "honest_fail",
    "silent_fail": "error",
    "error": "error",
}


async def _emit(on_event: EventCallback | None, event: dict) -> None:
    """安全触发同步或异步 SSE 事件回调，隔离推送错误以免中断主业务。"""
    if on_event is None:
        return
    try:
        outcome = on_event(event)
        if hasattr(outcome, "__await__"):
            await outcome
    except Exception:  # noqa: BLE001
        pass


def _record_solver_trace(tracker: UsageTracker, trace: list[dict]) -> None:
    """从 Agent trace 中提取 optimize_schedule 调用次数与求解毫秒数。"""
    for step in trace:
        if isinstance(step, dict) and step.get("node") == "tool" and step.get("tool") == "optimize_schedule":
            detail = step.get("detail") or {}
            ms = int(detail.get("solve_ms") or step.get("latency_ms") or 0)
            tracker.record("cpsat_solver", calls=1, latency_ms=ms)


def _build_token_usage(tracker: UsageTracker) -> TokenUsage:
    """汇总 UsageTracker 中各阶段（LLM / RAG / 求解器）用量，构造标准 TokenUsage 响应。"""
    prompt_sum, completion_sum, total_sum = tracker.totals()
    stages = {name: StageUsage(**bucket) for name, bucket in tracker.to_stages_dict().items()}
    return TokenUsage(
        prompt_tokens=prompt_sum,
        completion_tokens=completion_sum,
        total_tokens=total_sum,
        stages=stages,
    )


def _to_violation(item: dict) -> Violation:
    """将硬断言失败项字典转换为 API 输出所需的 Violation 结构。"""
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
            spot.setdefault("lat", poi.get("lat"))
            spot.setdefault("lon", poi.get("lon"))
            spot.setdefault("category", poi.get("category") or "")
            spot.setdefault("rating", poi.get("rating"))
            spot.setdefault("tags", (poi.get("tags") or [])[:4])
            spot.setdefault("photo", poi.get("photo") or "")
            spot.setdefault("photos", [item.get("url") for item in (poi.get("photos") or []) if item.get("url")][:3])
    breakdown = estimate_cost(request.model_dump(), data, poi_map)
    spot_tickets = breakdown.get("spot_tickets") or {}
    for day in data.get("days") or []:
        for spot in day.get("spots") or []:
            pid = str(spot.get("poi_id") or "")
            name = str(spot.get("name") or "")
            if str(spot.get("category") or "").lower() in ("food", "美食"):
                spot["ticket_cny"] = 0.0
            elif pid in spot_tickets:
                spot["ticket_cny"] = float(spot_tickets[pid])
            elif name in spot_tickets:
                spot["ticket_cny"] = float(spot_tickets[name])
    data["budget_breakdown"] = breakdown
    data["total_cost_cny"] = breakdown["total"]
    return Itinerary(**data)


class TripService:
    async def _preflight_fail(
        self,
        request: TravelRequest,
        preflight: dict,
        started: float,
        *,
        engine: str = "",
        session_id: str = "",
        parent_trip_id: int | None = None,
        revision_note: str = "",
        on_event: EventCallback | None = None,
    ) -> GenerateResponse:
        """预检拦截统一出口：记录 preflight 轨迹与 honest_fail 响应、落盘 SQLite 并推送 SSE 结束事件。"""
        elapsed_ms = int((time.time() - started) * 1000)
        step = {
            "step": 0,
            "node": "preflight",
            "tool": "preflight",
            "ok": False,
            "error_type": str(preflight.get("error_type") or "preflight"),
            "detail": {"message": preflight.get("message") or preflight.get("detail") or ""},
            "latency_ms": elapsed_ms,
            "tokens": {},
        }
        await _emit(on_event, {"event": "step", "data": step})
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
            engine=engine,
            token_usage=TokenUsage(),
            cost_cny=0.0,
            duration_ms=elapsed_ms,
            trip_id=0,
            session_id=session_id or uuid.uuid4().hex[:16],
            parent_trip_id=parent_trip_id,
            revision_note=revision_note,
            agent_trace=[step],
        )
        response.trip_id = await asyncio.to_thread(self._save, request, response)
        await _emit(on_event, {"event": "done", "data": response.model_dump()})
        return response

    async def generate(
        self,
        request: TravelRequest,
        engine: str = "g3",
        *,
        on_event: EventCallback | None = None,
    ) -> GenerateResponse:
        """engine=g3：CP-SAT 快速构造；g2/g2c：状态机；agent：纯 ReAct；hybrid：原生协同；langgraph：LangGraph StateGraph 协同。"""
        started = time.time()
        resolved_dest = resolve_destination(request.city)
        if resolved_dest["kind"] == "city" and resolved_dest["city"] != request.city:
            request = request.model_copy(update={"city": resolved_dest["city"]})
        request_dict = request.model_dump()
        session_id = uuid.uuid4().hex[:16]
        await _emit(on_event, {"event": "start", "data": {"engine": engine, "city": request.city, "days": request.days, "session_id": session_id}})

        preflight = await asyncio.to_thread(check_deterministic_preflight, request_dict)
        if preflight is not None:
            return await self._preflight_fail(request, preflight, started, engine=engine, session_id=session_id, on_event=on_event)

        if engine in ("g2", "g2c", "agent", "hybrid", "langgraph"):
            conflict = await check_hard_conflict(request_dict)
            if conflict is not None:
                return await self._preflight_fail(request, conflict, started, engine=engine, session_id=session_id, on_event=on_event)

        pois = await asyncio.to_thread(load_city_pois, request.city)
        if not pois:
            from app.core.errors import AppError

            raise AppError(404, "NO_POI_DATA", f"缺少 {request.city} 的 POI 数据，先运行 backend/scripts/fetch_pois.py")
        poi_map = {poi["id"]: poi for poi in pois}

        token_usage = TokenUsage()
        cost = 0.0
        infeasible_reason = ""
        trace: list[dict] = []
        with track_usage() as tracker:
            if engine == "g3":
                result = await asyncio.to_thread(schedule, request_dict, select_candidates(pois, request_dict, limit=15), poi_map)
                tracker.record("cpsat_solver", calls=1, latency_ms=int(result.get("solve_ms", 0) or 0))
                itinerary = result["itinerary"]
                checks = (await asyncio.to_thread(run_all, itinerary, request_dict, poi_map)) if itinerary else []
                status = "success" if checks and all(item["ok"] for item in checks) else ("honest_fail" if not itinerary else "partial")
                if not itinerary:
                    infeasible_reason = str(result.get("reason") or "预算/时间等硬约束下无可行行程")
                g3_step = {
                    "step": 1,
                    "node": "tool",
                    "tool": "optimize_schedule",
                    "ok": status == "success",
                    "error_type": "" if status == "success" else "solver_infeasible",
                    "detail": {
                        "ok": status == "success",
                        "solve_ms": result.get("solve_ms", 0),
                        "checks_passed": sum(1 for item in checks if item.get("ok")),
                        "checks_total": len(checks),
                    },
                    "latency_ms": result.get("solve_ms", 0),
                    "tokens": {},
                }
                await _emit(on_event, {"event": "step", "data": g3_step})
            elif engine in ("agent", "hybrid", "langgraph"):
                from app.core.errors import AppError

                try:
                    if engine == "langgraph":
                        from app.orchestrator.langgraph_agent import run_langgraph_agent

                        agent = await run_langgraph_agent(
                            request_dict,
                            pois,
                            mode="hybrid",
                            thread_id=session_id,
                            on_event=on_event,
                        )
                    else:
                        from app.orchestrator.tool_agent import run_tool_agent

                        agent = await run_tool_agent(request_dict, pois, mode=engine, on_event=on_event)
                except Exception as exc:  # noqa: BLE001  配置缺失/初始化失败给用户可读错误
                    raise AppError(503, "AGENT_UNAVAILABLE", f"Agent 模式暂不可用：{exc}") from exc
                itinerary = agent.get("itinerary")
                checks = agent.get("checks") or []
                usage = agent.get("usage") or {}
                prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
                completion_tokens = int(usage.get("completion_tokens", 0) or 0)
                tracker.record(
                    "agent_llm",
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    calls=int(usage.get("calls", 0) or (1 if prompt_tokens or completion_tokens else 0)),
                    latency_ms=int(usage.get("latency_ms", 0) or 0),
                )
                trace = agent.get("trace") or []
                _record_solver_trace(tracker, trace)
                input_price, output_price = prices_for(settings.model_name)
                cost = (prompt_tokens / 1_000_000) * input_price + (completion_tokens / 1_000_000) * output_price
                status = STATUS_MAP.get(agent.get("status", "error"), "error")
                infeasible_reason = str(agent.get("error") or "")
            else:
                agent = await run_agent(request_dict, pois, config=engine)
                itinerary = agent.get("itinerary")
                checks = agent.get("checks") or []
                usage = agent.get("usage") or {}
                prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
                completion_tokens = int(usage.get("completion_tokens", 0) or 0)
                tracker.record(
                    "planner_llm",
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    calls=int(agent.get("attempts", 1) or 1),
                    latency_ms=int(usage.get("latency_ms", 0) or 0),
                )
                input_price, output_price = prices_for(settings.model_name)
                cost = (prompt_tokens / 1_000_000) * input_price + (completion_tokens / 1_000_000) * output_price
                status = STATUS_MAP.get(agent.get("status", "error"), "error")
            token_usage = _build_token_usage(tracker)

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
            engine=engine,
            token_usage=token_usage,
            cost_cny=round(cost, 6),
            duration_ms=int((time.time() - started) * 1000),
            trip_id=0,
            session_id=session_id,
            agent_trace=trace,
        )
        response.trip_id = await asyncio.to_thread(self._save, request, response)
        await _emit(on_event, {"event": "done", "data": response.model_dump()})
        return response

    def _load_trip_with_history(self, trip_id: int) -> tuple[TravelRequest, dict, str, list[dict]]:
        """加载待修订行程及其所属 session_id 的完整版本链；旧记录若缺 session_id 会自动补写并提交。"""
        from app.core.errors import AppError

        with SessionLocal() as db:
            trip = db.get(Trip, trip_id)
            if trip is None:
                raise AppError(404, "NOT_FOUND", f"trip {trip_id} not found")
            request = TravelRequest(**json.loads(trip.request_json or "{}"))
            current_itinerary = json.loads(trip.itinerary_json or "{}")
            session_id = trip.session_id or f"s-{trip.id}"
            if not trip.session_id:
                trip.session_id = session_id
                db.commit()
            revisions = self._session_revisions_in_db(db, session_id)
            return request, current_itinerary, session_id, revisions

    def _session_revisions_in_db(self, db, session_id: str) -> list[dict]:
        """按主键升序查询同会话全部历史行程，生成带版本号与变更摘要的血缘列表。"""
        if not session_id:
            return []
        rows = db.scalars(select(Trip).where(Trip.session_id == session_id).order_by(Trip.id.asc())).all()
        items: list[dict] = []
        for version, row in enumerate(rows, start=1):
            diff_obj = json.loads(row.diff_json or "{}") if row.diff_json else {}
            items.append(
                {
                    "id": row.id,
                    "version": version,
                    "parent_trip_id": row.parent_trip_id,
                    "engine": row.engine or "g3",
                    "status": row.status,
                    "revision_note": row.revision_note or "",
                    "diff_summary": str(diff_obj.get("summary") or ""),
                    "cost_cny": row.cost_cny,
                    "created_at": row.created_at.isoformat(),
                }
            )
        return items

    async def list_revisions(self, trip_id: int) -> list[dict]:
        """异步查询某条行程所在会话的全部多轮修订版本链（无 session_id 时返回单版本记录）。"""
        def _query() -> list[dict]:
            from app.core.errors import AppError

            with SessionLocal() as db:
                trip = db.get(Trip, trip_id)
                if trip is None:
                    raise AppError(404, "NOT_FOUND", f"trip {trip_id} not found")
                if not trip.session_id:
                    return [
                        {
                            "id": trip.id,
                            "version": 1,
                            "parent_trip_id": trip.parent_trip_id,
                            "engine": trip.engine or "g3",
                            "status": trip.status,
                            "revision_note": trip.revision_note or "",
                            "diff_summary": "",
                            "cost_cny": trip.cost_cny,
                            "created_at": trip.created_at.isoformat(),
                        }
                    ]
                return self._session_revisions_in_db(db, trip.session_id)

        return await asyncio.to_thread(_query)

    async def revise(
        self,
        trip_id: int,
        instruction: str,
        scope: str = "",
        *,
        engine: str = "hybrid",
        on_event: EventCallback | None = None,
    ) -> GenerateResponse:
        """基于当前行程做多轮修订（默认 hybrid 神经符号协同），记录会话血缘与结构化 Diff。"""
        from app.core.errors import AppError
        from app.orchestrator.tool_agent import run_tool_agent

        started = time.time()
        request, current_itinerary, session_id, revisions = await asyncio.to_thread(self._load_trip_with_history, trip_id)
        request_dict = request.model_dump()
        await _emit(
            on_event,
            {
                "event": "start",
                "data": {"engine": engine, "city": request.city, "days": request.days, "parent_trip_id": trip_id, "session_id": session_id},
            },
        )

        preflight = await asyncio.to_thread(check_deterministic_preflight, request_dict, instruction)
        if preflight is not None:
            return await self._preflight_fail(
                request,
                preflight,
                started,
                engine=engine,
                session_id=session_id,
                parent_trip_id=trip_id,
                revision_note=instruction,
                on_event=on_event,
            )

        pois = await asyncio.to_thread(load_city_pois, request.city)
        if not pois:
            raise AppError(404, "NO_POI_DATA", f"缺少 {request.city} 的 POI 数据")
        poi_map = {poi["id"]: poi for poi in pois}
        full_instruction = f"只调整{scope}：{instruction}" if scope and scope != "全部行程" else instruction
        locked_days = locked_days_from_scope(current_itinerary, scope, request.days) if engine in ("hybrid", "langgraph") else {}
        with track_usage() as tracker:
            try:
                if engine == "langgraph":
                    from app.orchestrator.langgraph_agent import run_langgraph_agent

                    agent = await run_langgraph_agent(
                        request_dict,
                        pois,
                        mode="hybrid",
                        current_itinerary=current_itinerary,
                        instruction=full_instruction,
                        revision_history=revisions,
                        locked_days=locked_days,
                        thread_id=session_id,
                        on_event=on_event,
                    )
                else:
                    agent = await run_tool_agent(
                        request_dict,
                        pois,
                        mode=engine,
                        current_itinerary=current_itinerary,
                        instruction=full_instruction,
                        revision_history=revisions,
                        locked_days=locked_days,
                        on_event=on_event,
                    )
            except Exception as exc:  # noqa: BLE001
                raise AppError(503, "AGENT_UNAVAILABLE", f"Agent 调整暂不可用：{exc}") from exc
            usage = agent.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
            completion_tokens = int(usage.get("completion_tokens", 0) or 0)
            tracker.record(
                "agent_llm",
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                calls=int(usage.get("calls", 0) or (1 if prompt_tokens or completion_tokens else 0)),
                latency_ms=int(usage.get("latency_ms", 0) or 0),
            )
            trace = agent.get("trace") or []
            _record_solver_trace(tracker, trace)
            revise_token_usage = _build_token_usage(tracker)
        itinerary = agent.get("itinerary")
        checks = agent.get("checks") or []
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
                guardrail_step = {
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
                }
                trace = trace + [guardrail_step]
                await _emit(on_event, {"event": "step", "data": guardrail_step})
        input_price, output_price = prices_for(settings.model_name)
        cost = (prompt_tokens / 1_000_000) * input_price + (completion_tokens / 1_000_000) * output_price
        status = "success" if checks and all(item["ok"] for item in checks) else ("partial" if itinerary else "error")
        violations = [_to_violation(item) for item in checks if not item["ok"]]
        if not itinerary and not violations:
            violations = [Violation(type="infeasible", severity="high", detail=str(agent.get("error") or "Agent 未产出可行行程"))]
            if status == "error":
                status = "honest_fail"
        normalized_itinerary = await asyncio.to_thread(_to_itinerary, itinerary, request, poi_map)
        diff = (
            compute_itinerary_diff(current_itinerary, normalized_itinerary.model_dump())
            if normalized_itinerary is not None
            else None
        )
        response = GenerateResponse(
            request=request,
            itinerary=normalized_itinerary,
            violations=violations,
            status=status,
            engine=engine,
            token_usage=revise_token_usage,
            cost_cny=round(cost, 6),
            duration_ms=int((time.time() - started) * 1000),
            trip_id=0,
            session_id=session_id,
            parent_trip_id=trip_id,
            revision_note=instruction,
            diff=diff,
            agent_trace=trace,
        )
        response.trip_id = await asyncio.to_thread(self._save, request, response)
        await _emit(on_event, {"event": "done", "data": response.model_dump()})
        return response

    def _get_trip_sync(self, trip_id: int) -> dict:
        """同步读取单条行程详情：补全 POI 坐标/图片、重算最新费用明细与硬校验结果并附同会话修订链。"""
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
            spot_tickets = breakdown.get("spot_tickets") or {}
            for day in itinerary.get("days") or []:
                for spot in day.get("spots") or []:
                    pid = str(spot.get("poi_id") or "")
                    name = str(spot.get("name") or "")
                    if str(spot.get("category") or "").lower() in ("food", "美食"):
                        spot["ticket_cny"] = 0.0
                    elif pid in spot_tickets:
                        spot["ticket_cny"] = float(spot_tickets[pid])
                    elif name in spot_tickets:
                        spot["ticket_cny"] = float(spot_tickets[name])
            itinerary["budget_breakdown"] = breakdown
            itinerary["total_cost_cny"] = breakdown["total"]
            checks = _run_all(itinerary, request, poi_map) if itinerary.get("days") else []
            diff_obj = json.loads(trip.diff_json or "{}") if trip.diff_json else {}
            revisions = self._session_revisions_in_db(db, trip.session_id) if trip.session_id else []
            return {
                "id": trip.id,
                "request": request,
                "itinerary": itinerary,
                "violations": json.loads(trip.violations_json or "[]"),
                "checks": checks,
                "token_usage": json.loads(trip.token_usage_json or "{}"),
                "status": trip.status,
                "engine": trip.engine or "g3",
                "cost_cny": trip.cost_cny,
                "duration_ms": trip.duration_ms,
                "created_at": trip.created_at.isoformat(),
                "session_id": trip.session_id or "",
                "parent_trip_id": trip.parent_trip_id,
                "revision_note": trip.revision_note or "",
                "diff": diff_obj if diff_obj else None,
                "revisions": revisions,
                "agent_trace": json.loads(trip.trace_json or "[]"),
            }

    async def get_trip(self, trip_id: int) -> dict:
        """在线程池异步获取行程完整详情，避免 SQLite 查询与费用估算阻塞事件循环。"""
        return await asyncio.to_thread(self._get_trip_sync, trip_id)

    def _save(self, request: TravelRequest, response: GenerateResponse) -> int:
        """将生成的行程、违规项、Token 用量、Agent 轨迹及修订 Diff 持久化到 SQLite 并返回 trip_id。"""
        with SessionLocal() as db:
            trip = Trip(
                request_json=request.model_dump_json(),
                itinerary_json=(response.itinerary.model_dump_json() if response.itinerary else "{}"),
                violations_json=json.dumps([item.model_dump() for item in response.violations], ensure_ascii=False),
                token_usage_json=response.token_usage.model_dump_json(),
                status=response.status,
                engine=response.engine or "g3",
                cost_cny=response.cost_cny,
                duration_ms=response.duration_ms,
                trace_json=json.dumps(response.agent_trace, ensure_ascii=False),
                session_id=response.session_id or "",
                parent_trip_id=response.parent_trip_id,
                revision_note=response.revision_note or "",
                diff_json=json.dumps(response.diff or {}, ensure_ascii=False),
            )
            db.add(trip)
            db.commit()
            db.refresh(trip)
            return trip.id


def get_trip_service() -> TripService:
    """FastAPI 依赖注入工厂：返回 TripService 实例。"""
    return TripService()
