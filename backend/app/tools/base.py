"""工具统一契约：{ok, data} 或 {ok: false, error: {type, detail}}。"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

ERROR_TYPES = {"timeout", "empty", "bad_data", "not_found", "upstream"}


@dataclass
class ToolResult:
    ok: bool
    data: Any = None
    error: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"ok": self.ok, "data": self.data, "error": self.error, "meta": self.meta}


def error(kind: str, detail: str = "") -> ToolResult:
    assert kind in ERROR_TYPES
    return ToolResult(ok=False, error={"type": kind, "detail": detail})


async def with_retries(
    fn: Callable[[], Awaitable[ToolResult]],
    *,
    retries: int = 2,
    base_delay: float = 0.5,
) -> ToolResult:
    """L1：指数退避重试（只对 timeout/upstream 重试）。"""
    last: ToolResult | None = None
    for attempt in range(retries + 1):
        result = await fn()
        if result.ok:
            return result
        last = result
        if result.error.get("type") not in {"timeout", "upstream"}:
            return result
        await asyncio.sleep(base_delay * (2 ** attempt))
    return last or error("upstream", "unknown")
