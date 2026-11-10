"""缓存服务：TTL + 降级 + 命中率统计。"""
from __future__ import annotations

import json
from typing import Any

import redis.asyncio as redis

from app.cache.redis_client import create_redis_client


class CacheService:
    def __init__(self) -> None:
        self._client: redis.Redis | None = None
        self._hits = 0
        self._misses = 0

    async def start(self) -> None:
        self._client = await create_redis_client()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def available(self) -> bool:
        return self._client is not None

    async def get_json(self, key: str) -> Any | None:
        if self._client is None:
            self._misses += 1
            return None
        try:
            raw = await self._client.get(key)
        except Exception:  # noqa: BLE001
            self._misses += 1
            return None
        if raw is None:
            self._misses += 1
            return None
        self._hits += 1
        return json.loads(raw)

    async def set_json(self, key: str, value: Any, ttl_seconds: int) -> None:
        if self._client is None:
            return
        try:
            await self._client.set(key, json.dumps(value, ensure_ascii=False), ex=ttl_seconds)
        except Exception:  # noqa: BLE001
            return

    def stats(self) -> dict:
        total = self._hits + self._misses
        return {
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": (self._hits / total) if total else 0.0,
            "redis_available": self.available,
        }
