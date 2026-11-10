from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from app.services.export_service import ExportService, get_export_service

router = APIRouter(tags=["export"])


@router.get("/trip/{trip_id}/export.md", response_class=PlainTextResponse)
async def export_markdown(
    trip_id: int,
    service: ExportService = Depends(get_export_service),
) -> str:
    return await service.to_markdown(trip_id)
