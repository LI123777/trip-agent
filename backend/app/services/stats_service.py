"""统计与缓存单例。"""
from __future__ import annotations

from app.cache.cache_service import CacheService

cache_service = CacheService()


async def get_cache_stats() -> dict:
    return cache_service.stats()
