from __future__ import annotations

from fastapi import APIRouter, Depends

from app.services.guide_service import GuideService, get_guide_service

router = APIRouter(tags=["guides"])


@router.get("/guides/search")
async def search_guides(
    q: str,
    city: str | None = None,
    service: GuideService = Depends(get_guide_service),
) -> dict:
    return await service.search(query=q, city=city)
