"""行程服务门面：求解/编排 + 校验 + 保存。"""
from __future__ import annotations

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
    async def generate(self, request: TravelRequest, engine: str = "g3") -> GenerateResponse:
        """engine=g3：CP-SAT 快速构造（默认，零 LLM 成本）；g2/g2c：LLM Agent 循环。"""
        started = time.time()
        request_dict = request.model_dump()
        pois = load_city_pois(request.city)
        if not pois:
            from app.core.errors import AppError

            raise AppError(404, "NO_POI_DATA", f"缺少 {request.city} 的 POI 数据，先运行 backend/scripts/fetch_pois.py")
        poi_map = {poi["id"]: poi for poi in pois}

        token_usage = TokenUsage()
        cost = 0.0
        infeasible_reason = ""
        if engine == "g3":
            result = schedule(request_dict, select_candidates(pois, request_dict, limit=15), poi_map)
            itinerary = result["itinerary"]
            checks = run_all(itinerary, request_dict, poi_map) if itinerary else []
            status = "success" if checks and all(item["ok"] for item in checks) else ("honest_fail" if not itinerary else "partial")
            if not itinerary:
                infeasible_reason = str(result.get("reason") or "预算/时间等硬约束下无可行行程")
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
        response = GenerateResponse(
            request=request,
            itinerary=_to_itinerary(itinerary, request, poi_map),
            violations=violations,
            status=status,
            token_usage=token_usage,
            cost_cny=round(cost, 6),
            duration_ms=int((time.time() - started) * 1000),
            trip_id=0,
        )
        response.trip_id = self._save(request, response)
        return response

    async def get_trip(self, trip_id: int) -> dict:
        with SessionLocal() as db:
            trip = db.get(Trip, trip_id)
            if trip is None:
                from app.core.errors import AppError

                raise AppError(404, "NOT_FOUND", f"trip {trip_id} not found")
            request = json.loads(trip.request_json or "{}")
            itinerary = json.loads(trip.itinerary_json or "{}")
            from app.checks.itinerary import run_all
            from app.tools.poi_search import load_city_pois

            pois = load_city_pois(request.get("city", "")) if request.get("city") else []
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
            checks = run_all(itinerary, request, poi_map) if itinerary.get("days") else []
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
            }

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
            )
            db.add(trip)
            db.commit()
            db.refresh(trip)
            return trip.id


def get_trip_service() -> TripService:
    return TripService()
