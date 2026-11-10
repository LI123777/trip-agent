"""Redis 异步客户端；不可用时返回 None（缓存必须可降级）。"""
from __future__ import annotations

import redis.asyncio as redis

from app.config import settings


async def create_redis_client() -> redis.Redis | None:
    client = redis.from_url(settings.redis_url, decode_responses=True)
    try:
        await client.ping()
    except Exception:  # noqa: BLE001
        await client.aclose()
        return None
    return client
