"""轻量级按 IP 滑动窗口限流器，保护高成本 LLM / 视觉端点。"""
from __future__ import annotations

from collections import deque
import math
import re
import time
from typing import Deque

from fastapi import Request

from app.config import settings

# 仅对消耗 LLM / 视觉算力的 POST 写接口限流；只读与健康检查不拦截
_EXPENSIVE_POST_PATTERNS = (
    re.compile(r"^/trip/generate(?:/stream)?$"),
    re.compile(r"^/trip/\d+/revise(?:/stream)?$"),
    re.compile(r"^/vision/intake$"),
)


def is_rate_limited_route(method: str, path: str) -> bool:
    """判断该请求是否命中高成本限流白名单。"""
    if method.upper() != "POST":
        return False
    return any(pattern.match(path) for pattern in _EXPENSIVE_POST_PATTERNS)


def get_client_ip(request: Request) -> str:
    """提取客户端 IP（优先取反代透传的 X-Forwarded-For 首段）。"""
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip() or "unknown"
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def get_rpm_limit() -> int:
    """读取每分钟限流上限（0 表示关闭）。"""
    return settings.rate_limit_rpm


class SlidingWindowRateLimiter:
    """单进程内存滑动窗口限流器（60 秒窗口，零外部依赖）。"""

    def __init__(self, window_seconds: float = 60.0) -> None:
        self.window_seconds = window_seconds
        self._buckets: dict[str, Deque[float]] = {}

    def check(self, key: str, limit: int, now: float | None = None) -> tuple[bool, int, int]:
        """返回 (allowed, remaining, retry_after_sec)。"""
        if limit <= 0:
            return True, limit, 0
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        bucket = self._buckets.setdefault(key, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, math.ceil(self.window_seconds - (ts - bucket[0])))
            return False, 0, retry_after
        bucket.append(ts)
        return True, max(0, limit - len(bucket)), 0

    def reset(self) -> None:
        """清空全部限流计数（供单元测试隔离使用）。"""
        self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()
