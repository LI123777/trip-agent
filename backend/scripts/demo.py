# -*- coding: utf-8 -*-
"""端到端 demo：跑一条请求，打印行程、断言结果、延迟与 trace 路径。

用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/demo.py --config g3          # CP-SAT 确定性版本（默认，零 LLM 成本）
    python backend/scripts/demo.py --config g2          # LLM Agent 循环（GLM/DeepSeek）
    python backend/scripts/demo.py --request '{"city":"成都","days":3,"budget_cny":2500,"interests":["美食","历史"],"constraints":[{"text":"不早起","kind":"soft"}]}'
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from app.checks.itinerary import run_all  # noqa: E402
from app.llm.client import LLMClient  # noqa: E402
from app.orchestrator.loop import default_chat_fn, run_agent  # noqa: E402
from app.optimizer.cpsat_scheduler import schedule  # noqa: E402
from app.tools.poi_search import load_city_pois, select_candidates  # noqa: E402
from app.trace import TraceWriter  # noqa: E402

DEFAULT_REQUEST = {
    "city": "北京",
    "days": 2,
    "budget_cny": 2000,
    "interests": ["历史", "美食"],
    "constraints": [{"text": "不早起", "kind": "soft"}],
}


def print_itinerary(request: dict, itinerary: dict | None, pois: dict) -> None:
    print(f"\n城市：{request.get('city')} ｜ 天数：{request.get('days')} ｜ 预算：{request.get('budget_cny')} 元 "
          f"｜ 兴趣：{request.get('interests')}")
    if not itinerary:
        print("（无行程）")
        return
    for day in itinerary.get("days") or []:
        print(f"\n第 {day.get('day')} 天")
        for spot in day.get("spots") or []:
            poi = pois.get(spot.get("poi_id")) or {}
            print(
                f"  {spot.get('start', '')}–{spot.get('end', '')}  {spot.get('name', '')}"
                f"  ｜ {poi.get('category', '')} ｜ 门票 ¥{poi.get('ticket_cny', 0)}"
                f" ｜ 评分 {poi.get('rating', '-')}"
            )
    total_ticket = sum(float(pois.get(spot.get("poi_id"), {}).get("ticket_cny") or 0)
                       for day in itinerary.get("days") or [] for spot in day.get("spots") or [])
    print(f"\n门票合计：¥{total_ticket:.0f} / 预算 ¥{request.get('budget_cny')}")


async def main_async(args: argparse.Namespace) -> int:
    request = json.loads(args.request) if args.request else DEFAULT_REQUEST
    city = request.get("city", "北京")
    pois = load_city_pois(city)
    if not pois:
        print(f"缺少 {city} POI 数据，先跑 backend/scripts/fetch_pois.py")
        return 1
    poi_map = {poi["id"]: poi for poi in pois}

    trace_path = None
    if args.config == "g3":
        result = schedule(request, select_candidates(pois, request, limit=15), poi_map)
        itinerary = result["itinerary"]
        checks = run_all(itinerary, request, poi_map) if itinerary else []
        latency_ms = result["solve_ms"]
        tokens = {"prompt": 0, "completion": 0}
        attempts = 1
    else:
        llm = LLMClient()
        trace = TraceWriter(run_id=f"demo-{int(time.time() * 1000)}")
        trace_path = str(trace.path)
        started = time.time()
        result = await run_agent(request, pois, config=args.config, chat_fn=default_chat_fn(llm), trace=trace)
        itinerary = result["itinerary"]
        checks = result["checks"]
        latency_ms = int((time.time() - started) * 1000)
        tokens = {"prompt": result["usage"]["prompt_tokens"], "completion": result["usage"]["completion_tokens"]}
        attempts = result["attempts"]

    print_itinerary(request, itinerary, poi_map)
    print(f"\n配置 = {args.config} ｜ 状态 = {result.get('status')} ｜ 尝试 = {attempts} ｜ "
          f"{latency_ms}ms ｜ tokens {tokens['prompt']}/{tokens['completion']}")
    print("\n断言：")
    for check in checks:
        print(f"  {'PASS' if check['ok'] else 'FAIL'}  {check['check']}" + ("" if check["ok"] else f"  ({check.get('error_type')})"))
    if trace_path:
        print(f"\ntrace: {trace_path}")

    RESULT_PATH = BACKEND / "results" / "demo_itinerary.json"
    RESULT_PATH.write_text(
        json.dumps({"request": request, "config": args.config, "status": result.get("status"),
                    "itinerary": itinerary, "checks": checks, "latency_ms": latency_ms,
                    "tokens": tokens, "trace_path": trace_path}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print(f"结果写入: {RESULT_PATH}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="demo")
    parser.add_argument("--config", default="g3", choices=["g3", "g2", "g2c"])
    parser.add_argument("--request", default=None, help="JSON 请求字符串（默认北京2天历史+美食）")
    raise SystemExit(asyncio.run(main_async(parser.parse_args())))
