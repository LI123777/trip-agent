"""TraceWriter 单元测试（不用 tmp_path：DSH 沙箱下临时目录可能不可写）。"""
from __future__ import annotations

import json
from pathlib import Path

from app.trace import TraceWriter

RESULTS_DIR = Path(__file__).resolve().parents[1] / "results"


def test_trace_writer_roundtrip() -> None:
    path = RESULTS_DIR / "_trace_test.jsonl"
    if path.exists():
        path.unlink()
    try:
        writer = TraceWriter(run_id="test-run", path=path)
        writer.write(step=1, node="tool", tool="poi_search", ok=True, detail={"n": 5}, latency_ms=3)
        writer.write(step=2, node="llm", tool="deepseek", ok=False, error_type="invalid_json", tokens={"prompt": 10})

        lines = path.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 2
        first = json.loads(lines[0])
        assert first["run_id"] == "test-run"
        assert first["tool"] == "poi_search"
        assert first["ok"] is True
        second = json.loads(lines[1])
        assert second["error_type"] == "invalid_json"
        assert second["tokens"] == {"prompt": 10}
    finally:
        if path.exists():
            path.unlink()
