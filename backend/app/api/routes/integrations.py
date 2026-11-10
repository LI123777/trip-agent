"""集成状态查询：前端/运维可查看当前费用数据源与降级配置（不暴露密钥）。"""
from __future__ import annotations

from fastapi import APIRouter

from app.integrations.providers import provider_status

router = APIRouter(tags=["integrations"])


@router.get("/integrations/status")
async def integrations_status() -> dict:
    return provider_status()
