# -*- coding: utf-8 -*-
"""噪声底：10 条 dev × 3 次重跑（G2，temperature=0.1），统计状态翻转率。

用法：
    cd D:\agent_program\trip-agent\backend
    python scripts/noise_floor.py
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from app.eval.runner import load_requests  # noqa: E402
from app.llm.client import LLMClient  # noqa: E402
from app.orchestrator.loop import default_chat_fn, run_agent  # noqa: E402
from app.tools.poi_search import load_city_pois  # noqa: E402

REPEATS = 3


async def main() -> int:
    items = load_requests("data/requests/eval_set.jsonl", split="dev")
    sample = items[::4][:10]
    pois_by_city = {city: load_city_pois(city) for city in ("北京", "成都")}
    llm = LLMClient()
    chat = default_chat_fn(llm, temperature=0.1)
    semaphore = asyncio.Semaphore(4)

    async def one(item: dict, repeat: int) -> dict:
        request = item["request"]
        async with semaphore:
            result = await run_agent(
                request,
                pois_by_city[request["city"]],
                config="g2",
                chat_fn=chat,
            )
            return {
                "id": item["id"],
                "repeat": repeat,
                "status": result["status"],
                "attempts": result["attempts"],
                "failures": [check["check"] for check in result["checks"] if not check["ok"]],
            }

    rows: list[dict] = []
    for index, item in enumerate(sample):
        for repeat in range(REPEATS):
            row = await one(item, repeat)
            rows.append(row)
        print(f"  {item['id']} done")

    by_id: dict[str, list[str]] = {}
    for row in rows:
        by_id.setdefault(row["id"], []).append(row["status"])
    flipped = sum(1 for statuses in by_id.values() if len(set(statuses)) > 1)
    summary = {
        "model": llm.model,
        "n_requests": len(sample),
        "repeats": REPEATS,
        "request_ids": list(by_id),
        "flip_requests": flipped,
        "flip_rate": flipped / len(sample) if sample else 0.0,
        "temperature": 0.1,
        "config": "g2",
        "rows": rows,
    }
    Path("results/noise_floor.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"\n噪声底: {len(sample)} 条 × {REPEATS} 次")
    print(f"  状态翻转请求: {flipped}/{len(sample)} = {summary['flip_rate']:.3f}")
    for request_id, statuses in by_id.items():
        print(f"    {request_id}: {statuses}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
