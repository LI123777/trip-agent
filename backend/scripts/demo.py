# -*- coding: utf-8 -*-
"""端到端 CLI 演示：支持 g3 / g2 / g2c / agent / hybrid 五种引擎，输出全成本账单、硬/软约束与工具轨迹。

用法：
    python backend/scripts/demo.py --config g3          # CP-SAT 确定性求解（默认，零 LLM 成本，离线可跑）
    python backend/scripts/demo.py --config hybrid      # Neuro-Symbolic Hybrid Agent（需配置 LLM_API_KEY）
    python backend/scripts/demo.py --config agent       # 原生 ReAct Function Calling Agent
    python backend/scripts/demo.py --config g2          # 状态机 Agent + 规则修复
    python backend/scripts/demo.py --request '{"city":"北京","days":3,"budget_cny":2700,"hotel_level":"舒适型","interests":["历史","美食"],"constraints":[{"text":"不早起","kind":"soft"}]}'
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
from app.checks.soft_constraints import evaluate_soft_constraints  # noqa: E402
from app.config import settings  # noqa: E402
from app.llm.client import LLMClient  # noqa: E402
from app.optimizer.cpsat_scheduler import schedule  # noqa: E402
from app.orchestrator.loop import default_chat_fn, run_agent  # noqa: E402
from app.orchestrator.tool_agent import run_tool_agent  # noqa: E402
from app.tools.poi_search import load_city_pois, select_candidates  # noqa: E402
from app.trace import TraceWriter  # noqa: E402
from app.utils.cost_model import estimate_cost  # noqa: E402

DEFAULT_REQUEST = {
    "city": "北京",
    "days": 2,
    "budget_cny": 2000,
    "hotel_level": "舒适型",
    "travelers": 1,
    "interests": ["历史", "美食"],
    "constraints": [{"text": "不早起", "kind": "soft"}],
}


def print_itinerary(request: dict, itinerary: dict | None, pois: dict) -> dict | None:
    print(
        f"\n城市：{request.get('city')} ｜ 天数：{request.get('days')} ｜ 预算：¥{request.get('budget_cny')} "
        f"｜ 酒店档次：{request.get('hotel_level', '舒适型')} ｜ 兴趣：{request.get('interests')}"
    )
    constraints = [c.get("text") for c in (request.get("constraints") or []) if isinstance(c, dict) and c.get("text")]
    if constraints:
        print(f"约束：{', '.join(constraints)}")
    if not itinerary:
        print("（无可行行程）")
        return None
    for day in itinerary.get("days") or []:
        print(f"\n第 {day.get('day')} 天")
        for spot in day.get("spots") or []:
            poi = pois.get(spot.get("poi_id")) or {}
            print(
                f"  {spot.get('start', '')}–{spot.get('end', '')}  {spot.get('name', '')}"
                f"  ｜ {poi.get('category', '')} ｜ 门票 ¥{poi.get('ticket_cny', 0)}"
                f" ｜ 评分 {poi.get('rating', '-')}"
            )

    cost = estimate_cost(request, itinerary, pois)
    hotel_label = cost.get("hotel_name") or cost.get("hotel_level")
    print("\n全成本账单：")
    print(
        f"  门票 ¥{cost['tickets']} + 酒店 ¥{cost['hotel']} ({hotel_label}, {cost['hotel_nights']}晚) "
        f"+ 餐饮 ¥{cost['meals']} + 市内交通 ¥{cost['local_transport']}"
        + (f" + 城际路费 ¥{cost['intercity_transport']} ({cost['intercity_mode']})" if cost["intercity_transport"] else "")
    )
    budget_flag = "预算内" if cost["within_budget"] else "超预算"
    print(f"  合计：¥{cost['total']} / 预算 ¥{cost['budget_cny']}（{budget_flag}）")
    return cost


async def main_async(args: argparse.Namespace) -> int:
    request = json.loads(args.request) if args.request else DEFAULT_REQUEST
    city = request.get("city", "北京")
    pois = load_city_pois(city)
    if not pois:
        print(f"缺少 {city} POI 数据，请先运行 backend/scripts/fetch_pois.py")
        return 1
    poi_map = {poi["id"]: poi for poi in pois}

    if args.config != "g3" and not settings.llm_api_key:
        print(
            f"[提示] --config {args.config} 需要配置 .env 中的 LLM_API_KEY；"
            "若离线演示请运行：python backend/scripts/demo.py --config g3"
        )
        return 2

    trace_path = None
    agent_trace: list[dict] = []
    if args.config == "g3":
        result = schedule(request, select_candidates(pois, request, limit=15), poi_map)
        itinerary = result["itinerary"]
        checks = run_all(itinerary, request, poi_map) if itinerary else []
        latency_ms = int(result["solve_ms"])
        tokens = {"prompt": 0, "completion": 0}
        attempts = 1
    elif args.config in ("agent", "hybrid"):
        started = time.time()
        result = await run_tool_agent(request, pois, mode=args.config)
        itinerary = result.get("itinerary")
        checks = result.get("checks") or (run_all(itinerary, request, poi_map) if itinerary else [])
        latency_ms = int((time.time() - started) * 1000)
        usage = result.get("usage") or {}
        tokens = {
            "prompt": int(usage.get("prompt_tokens", 0) or 0),
            "completion": int(usage.get("completion_tokens", 0) or 0),
        }
        attempts = int(usage.get("calls", 0) or 0)
        agent_trace = result.get("trace") or []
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

    cost = print_itinerary(request, itinerary, poi_map)
    soft = evaluate_soft_constraints(itinerary, request, poi_map)

    print(
        f"\n引擎 = {args.config} ｜ 状态 = {result.get('status')} ｜ LLM步数/尝试 = {attempts} ｜ "
        f"耗时 = {latency_ms}ms ｜ tokens = {tokens['prompt']}/{tokens['completion']}"
    )
    if agent_trace:
        tools_called = [step.get("tool") for step in agent_trace if step.get("node") == "tool" and step.get("tool")]
        print(f"工具调用轨迹（{len(tools_called)} 次）：{' -> '.join(tools_called)}")

    print("\n硬约束断言（8 类）：")
    for check in checks:
        suffix = "" if check["ok"] else f"  ({check.get('error_type')}: {check.get('detail', '')})"
        print(f"  {'PASS' if check['ok'] else 'FAIL'}  {check['check']}{suffix}")

    if soft["checks"]:
        print(f"\n软约束半结构化校验（{soft['satisfied']}/{soft['applicable']}）：")
        for item in soft["checks"]:
            print(f"  {'PASS' if item['ok'] else 'FAIL'}  {item['rule']}  — {item['detail']}")

    if trace_path:
        print(f"\ntrace: {trace_path}")

    result_path = BACKEND / "results" / "demo_itinerary.json"
    result_path.write_text(
        json.dumps(
            {
                "request": request,
                "config": args.config,
                "status": result.get("status"),
                "itinerary": itinerary,
                "cost_breakdown": cost,
                "checks": checks,
                "soft_constraints": soft,
                "latency_ms": latency_ms,
                "tokens": tokens,
                "agent_trace": agent_trace,
                "trace_path": trace_path,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"结果写入: {result_path}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="demo")
    parser.add_argument("--config", default="g3", choices=["g3", "g2", "g2c", "agent", "hybrid"])
    parser.add_argument("--request", default=None, help="JSON 请求字符串（默认北京2天舒适型历史+美食）")
    raise SystemExit(asyncio.run(main_async(parser.parse_args())))
