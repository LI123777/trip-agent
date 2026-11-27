"""历史服务：SQLAlchemy CRUD。"""
from __future__ import annotations

import asyncio
import json

from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.models.db_models import Trip
from app.models.schemas import TripStatsResponse, TripSummary
from app.rag.reranker import rerank_cache_stats
from app.services.stats_service import cache_service


def _percentile_int(values: list[int], ratio: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * ratio))))
    return int(ordered[idx])


def _to_summary(trip: Trip) -> TripSummary:
    request = json.loads(trip.request_json or "{}")
    return TripSummary(
        id=trip.id,
        city=request.get("city", ""),
        days=request.get("days", 0),
        status=trip.status,
        cost_cny=trip.cost_cny,
        created_at=trip.created_at.isoformat(),
    )


class HistoryService:
    def _list_sync(self, page: int, size: int) -> list[TripSummary]:
        with SessionLocal() as db:
            trips = db.scalars(select(Trip).order_by(Trip.id.desc()).offset((page - 1) * size).limit(size)).all()
            return [_to_summary(trip) for trip in trips]

    async def list_trips(self, page: int = 1, size: int = 20) -> list[TripSummary]:
        return await asyncio.to_thread(self._list_sync, page, size)

    def _delete_sync(self, trip_id: int) -> None:
        with SessionLocal() as db:
            trip = db.get(Trip, trip_id)
            if trip is None:
                from app.core.errors import AppError

                raise AppError(404, "NOT_FOUND", f"trip {trip_id} not found")
            db.delete(trip)
            db.commit()

    async def delete(self, trip_id: int) -> None:
        await asyncio.to_thread(self._delete_sync, trip_id)

    def _delete_many_sync(self, ids: list[int]) -> tuple[int, list[int]]:
        unique_ids = list(dict.fromkeys(ids))
        with SessionLocal() as db:
            existing = set(db.scalars(select(Trip.id).where(Trip.id.in_(unique_ids))).all())
            if existing:
                db.execute(delete(Trip).where(Trip.id.in_(existing)))
                db.commit()
        not_found = [trip_id for trip_id in unique_ids if trip_id not in existing]
        return len(existing), not_found

    async def delete_many(self, ids: list[int]) -> tuple[int, list[int]]:
        """批量删除；返回 (实际删除数, 不存在的 id 列表)。"""
        return await asyncio.to_thread(self._delete_many_sync, ids)

    def _stats_sync(self, engine: str | None = None) -> TripStatsResponse:
        with SessionLocal() as db:
            stmt = select(Trip)
            if engine:
                stmt = stmt.where(Trip.engine == engine)
            trips = db.scalars(stmt).all()

        total = len(trips)
        by_engine: dict[str, int] = {}
        by_status: dict[str, int] = {}
        durations: list[int] = []
        total_cost = 0.0
        prompt_sum = 0
        completion_sum = 0
        total_tok_sum = 0
        by_stage: dict[str, dict[str, int]] = {}

        for row in trips:
            eng = row.engine or "g3"
            by_engine[eng] = by_engine.get(eng, 0) + 1
            st = row.status or "unknown"
            by_status[st] = by_status.get(st, 0) + 1
            durations.append(int(row.duration_ms or 0))
            total_cost += float(row.cost_cny or 0.0)

            usage = json.loads(row.token_usage_json or "{}") if row.token_usage_json else {}
            if not isinstance(usage, dict):
                continue
            p = int(usage.get("prompt_tokens", 0) or 0)
            c = int(usage.get("completion_tokens", 0) or 0)
            t = int(usage.get("total_tokens", 0) or (p + c))
            prompt_sum += p
            completion_sum += c
            total_tok_sum += t

            stages = usage.get("stages")
            if isinstance(stages, dict) and stages:
                for stage_name, stage_data in stages.items():
                    if not isinstance(stage_data, dict):
                        continue
                    agg = by_stage.setdefault(
                        str(stage_name),
                        {
                            "prompt_tokens": 0,
                            "completion_tokens": 0,
                            "total_tokens": 0,
                            "calls": 0,
                            "cache_hits": 0,
                            "latency_ms": 0,
                        },
                    )
                    for field in agg:
                        agg[field] += int(stage_data.get(field, 0) or 0)
            elif t > 0:
                # 兼容历史未分阶段的旧记录，归类到 legacy_llm 保持账单守恒
                agg = by_stage.setdefault(
                    "legacy_llm",
                    {
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "total_tokens": 0,
                        "calls": 0,
                        "cache_hits": 0,
                        "latency_ms": 0,
                    },
                )
                agg["prompt_tokens"] += p
                agg["completion_tokens"] += c
                agg["total_tokens"] += t
                agg["calls"] += 1

        success_count = by_status.get("success", 0)
        avg_ms = int(round(sum(durations) / total)) if total else 0
        return TripStatsResponse(
            engine_filter=engine,
            total_trips=total,
            by_engine=by_engine,
            by_status=by_status,
            success_rate=round(success_count / total, 4) if total else 0.0,
            latency_ms={
                "avg": avg_ms,
                "p50": _percentile_int(durations, 0.5),
                "p95": _percentile_int(durations, 0.95),
            },
            total_cost_cny=round(total_cost, 6),
            token_usage={
                "prompt_tokens": prompt_sum,
                "completion_tokens": completion_sum,
                "total_tokens": total_tok_sum,
                "by_stage": by_stage,
            },
            cache={
                "redis": cache_service.stats(),
                "rerank": rerank_cache_stats(),
            },
        )

    async def get_stats(self, engine: str | None = None) -> TripStatsResponse:
        """FinOps 全局聚合统计（支持按 engine 过滤）。"""
        return await asyncio.to_thread(self._stats_sync, engine)


def get_history_service() -> HistoryService:
    return HistoryService()
