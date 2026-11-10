from __future__ import annotations

from fastapi import APIRouter

from app.config import settings
from app.services.stats_service import cache_service

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "model": settings.model_name,
        "prompt_version": settings.prompt_version,
        "redis_available": cache_service.available,
    }
