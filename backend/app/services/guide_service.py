"""攻略检索服务：RAG retriever + Redis 缓存。"""
from __future__ import annotations

import hashlib

from app.rag.retriever import retrieve
from app.services.stats_service import cache_service


def guide_cache_key(query: str, city: str | None = None) -> str:
    """跨进程稳定的 SHA-256 缓存键（避免 Python 内置 hash() 随机化导致重启失效）。"""
    normalized = query.strip()
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]
    return f"trip:guide:{city or 'all'}:{digest}"


class GuideService:
    async def search(self, query: str, city: str | None = None) -> dict:
        key = guide_cache_key(query, city)
        cached = await cache_service.get_json(key)
        if cached is not None:
            return {"ok": True, "hits": cached, "cached": True}
        hits = await retrieve(query=query, city=city, top_k=5)
        await cache_service.set_json(key, hits, ttl_seconds=3600)
        return {"ok": True, "hits": hits, "cached": False}


def get_guide_service() -> GuideService:
    return GuideService()
