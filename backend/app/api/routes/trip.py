from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.models.schemas import GenerateResponse, TravelRequest, TripReviseRequest
from app.services.trip_service import TripService, get_trip_service

router = APIRouter(tags=["trip"])


@router.post("/trip/generate", response_model=GenerateResponse)
async def generate_trip(
    request: TravelRequest,
    engine: str = Query("g3", pattern="^(g3|g2|g2c|agent)$"),
    service: TripService = Depends(get_trip_service),
) -> GenerateResponse:
    """engine=agent：function calling Agent；g3：CP-SAT；g2/g2c：旧状态机。"""
    return await service.generate(request, engine=engine)


@router.post("/trip/{trip_id}/revise", response_model=GenerateResponse)
async def revise_trip(
    trip_id: int,
    payload: TripReviseRequest,
    service: TripService = Depends(get_trip_service),
) -> GenerateResponse:
    """让 Agent 基于当前行程做一次真实修改，生成新行程。"""
    return await service.revise(trip_id, payload.instruction, scope=payload.scope)


@router.get("/trip/{trip_id}")
async def get_trip(trip_id: int, service: TripService = Depends(get_trip_service)) -> dict:
    return await service.get_trip(trip_id)
