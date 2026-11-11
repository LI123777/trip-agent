from __future__ import annotations

from fastapi import APIRouter, Depends

from app.models.schemas import TripBatchDeleteRequest, TripSummary
from app.services.history_service import HistoryService, get_history_service

router = APIRouter(tags=["history"])


@router.get("/trips", response_model=list[TripSummary])
async def list_trips(
    page: int = 1,
    size: int = 20,
    service: HistoryService = Depends(get_history_service),
) -> list[TripSummary]:
    return await service.list_trips(page=page, size=size)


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
