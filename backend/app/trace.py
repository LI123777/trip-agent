"""JSONL trace：每步一条，支持按 run_id 还原。"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from app.config import RESULTS_DIR


class TraceWriter:
    def __init__(self, run_id: str | None = None, path: str | Path | None = None) -> None:
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.path = Path(path or RESULTS_DIR / "traces" / f"{self.run_id}.jsonl")
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, *, step: int, node: str, tool: str = "", ok: bool = True, error_type: str = "", detail: Any = None, latency_ms: int = 0, tokens: dict | None = None) -> None:
        record = {
            "run_id": self.run_id,
            "step": step,
            "node": node,
            "tool": tool,
            "ok": ok,
            "error_type": error_type,
            "detail": detail or {},
            "latency_ms": latency_ms,
            "tokens": tokens or {},
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
