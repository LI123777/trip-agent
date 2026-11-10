from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile

from app.services.vision_service import VisionService, get_vision_service

router = APIRouter(tags=["vision"])


@router.post("/vision/intake")
async def vision_intake(
    file: UploadFile = File(...),
    service: VisionService = Depends(get_vision_service),
) -> dict:
    return await service.intake(file)
