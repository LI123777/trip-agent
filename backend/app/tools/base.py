"""工具统一契约：{ok, data} 或 {ok: false, error: {type, detail}}。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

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
