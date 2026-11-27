"""协程隔离的分阶段 FinOps 用量采集器（基于 contextvars，高并发零串扰）。"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterator


@dataclass
class _StageBucket:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    calls: int = 0
    cache_hits: int = 0
    latency_ms: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "calls": self.calls,
            "cache_hits": self.cache_hits,
            "latency_ms": self.latency_ms,
        }


class UsageTracker:
    """单次请求生命周期内的分阶段 Token / 调用次数 / 缓存命中 / 延迟采集器。"""

    def __init__(self) -> None:
        self._stages: dict[str, _StageBucket] = {}

    def record(
        self,
        stage: str,
        *,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int | None = None,
        calls: int = 1,
        cache_hits: int = 0,
        latency_ms: int = 0,
    ) -> None:
        key = str(stage or "unknown").strip() or "unknown"
        bucket = self._stages.get(key)
        if bucket is None:
            bucket = _StageBucket()
            self._stages[key] = bucket
        p = max(0, int(prompt_tokens or 0))
        c = max(0, int(completion_tokens or 0))
        t = max(p + c, int(total_tokens or 0)) if total_tokens is not None else (p + c)
        bucket.prompt_tokens += p
        bucket.completion_tokens += c
        bucket.total_tokens += t
        bucket.calls += max(0, int(calls or 0))
        bucket.cache_hits += max(0, int(cache_hits or 0))
        bucket.latency_ms += max(0, int(latency_ms or 0))

    def to_stages_dict(self) -> dict[str, dict[str, int]]:
        return {name: bucket.to_dict() for name, bucket in self._stages.items()}

    def totals(self) -> tuple[int, int, int]:
        prompt = sum(b.prompt_tokens for b in self._stages.values())
        completion = sum(b.completion_tokens for b in self._stages.values())
        total = sum(b.total_tokens for b in self._stages.values())
        return prompt, completion, total


usage_tracker_ctx: ContextVar[UsageTracker | None] = ContextVar("usage_tracker", default=None)


@contextmanager
def track_usage() -> Iterator[UsageTracker]:
    """开启协程隔离的用量采集上下文，退出时自动复原。"""
    tracker = UsageTracker()
    token = usage_tracker_ctx.set(tracker)
    try:
        yield tracker
    finally:
        usage_tracker_ctx.reset(token)


def record_stage_usage(
    stage: str,
    *,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    total_tokens: int | None = None,
    calls: int = 1,
    cache_hits: int = 0,
    latency_ms: int = 0,
) -> None:
    """向当前协程上下文的 UsageTracker 上报一次阶段调用；无活跃上下文时安全 no-op。"""
    tracker = usage_tracker_ctx.get()
    if tracker is None:
        return
    tracker.record(
        stage,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        calls=calls,
        cache_hits=cache_hits,
        latency_ms=latency_ms,
    )
