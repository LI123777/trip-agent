from __future__ import annotations

from fastapi import APIRouter, Depends

from app.models.schemas import TripBatchDeleteRequest, TripStatsResponse, TripSummary
from app.services.history_service import HistoryService, get_history_service

router = APIRouter(tags=["history"])


@router.get("/trips", response_model=list[TripSummary])
async def list_trips(
    page: int = 1,
    size: int = 20,
    service: HistoryService = Depends(get_history_service),
) -> list[TripSummary]:
    return await service.list_trips(page=page, size=size)


@router.get("/trips/stats", response_model=TripStatsResponse)
async def trips_stats(
    engine: str | None = None,
    service: HistoryService = Depends(get_history_service),
) -> TripStatsResponse:
    """FinOps 可观测性看板：按引擎/阶段汇总行程请求量、成功率、P50/P95 延迟、Token 账单与缓存命中率。"""
    return await service.get_stats(engine=engine)


@router.delete("/trip/{trip_id}")
async def delete_trip(trip_id: int, service: HistoryService = Depends(get_history_service)) -> dict:
    await service.delete(trip_id)
    return {"ok": True}


@router.post("/trips/batch-delete")
async def batch_delete_trips(
    payload: TripBatchDeleteRequest,
    service: HistoryService = Depends(get_history_service),
) -> dict:
    deleted, not_found = await service.delete_many(payload.ids)
    return {"ok": True, "deleted": deleted, "not_found": not_found}
