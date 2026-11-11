"""酒店名录 API：前端选具体酒店用。"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.hotels.catalog import list_hotels

router = APIRouter(tags=["hotels"])


@router.get("/hotels")
async def get_hotels(
    city: str = Query(..., description="城市名，如 北京"),
    level: str | None = Query(None, description="经济型/舒适型/豪华型；不传则用舒适型"),
    nights: int = Query(1, ge=0, le=30),
    travelers: int = Query(2, ge=1, le=20),
    hotel_name: str | None = Query(None, description="已选酒店名，用于回显/换酒店"),
) -> dict:
    return list_hotels(
        city,
        level=level,
        nights=nights,
        guests=travelers,
        limit=6,
        preferred_name=hotel_name,
    )
