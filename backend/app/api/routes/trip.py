from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.models.schemas import GenerateResponse, TravelRequest
from app.services.trip_service import TripService, get_trip_service

router = APIRouter(tags=["trip"])


@router.post("/trip/generate", response_model=GenerateResponse)
async def generate_trip(
    request: TravelRequest,
    engine: str = Query("g3", pattern="^(g3|g2|g2c)$"),
    service: TripService = Depends(get_trip_service),
) -> GenerateResponse:
    """engine=g3（默认）：CP-SAT 快速构造；engine=g2/g2c：LLM Agent 循环（慢、按模型计费）。"""
    return await service.generate(request, engine=engine)


@router.get("/trip/{trip_id}")
async def get_trip(trip_id: int, service: TripService = Depends(get_trip_service)) -> dict:
    return await service.get_trip(trip_id)
