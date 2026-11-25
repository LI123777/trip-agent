from __future__ import annotations

from fastapi import APIRouter, Depends

from app.models.schemas import RunSummary
from app.services.eval_service import EvalService, get_eval_service

router = APIRouter(tags=["eval"])


@router.get("/eval/summary")
async def eval_summary(service: EvalService = Depends(get_eval_service)) -> dict:
    return await service.summary()


@router.get("/eval/rag")
async def eval_rag(service: EvalService = Depends(get_eval_service)) -> dict:
    return await service.rag_summary()


@router.get("/eval/runs", response_model=list[RunSummary])
async def eval_runs(service: EvalService = Depends(get_eval_service)) -> list[RunSummary]:
    return await service.list_runs()
