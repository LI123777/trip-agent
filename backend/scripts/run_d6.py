# -*- coding: utf-8 -*-
"""D6 实验：G2 / G3 / M2（多智能体）/ best-of-3 对比 + LLM judge + 契约集评测。

用法：
    cd D:\agent_program\trip-agent\backend
    python scripts/run_d6.py
"""
from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from app.checks import contracts as contract_checks  # noqa: E402
from app.checks.itinerary import run_all  # noqa: E402
from app.eval.judges import absolute_judge, pairwise_judge  # noqa: E402
from app.eval.runner import load_requests  # noqa: E402
from app.llm.client import LLMClient  # noqa: E402
from app.optimizer.cpsat_scheduler import schedule  # noqa: E402
from app.orchestrator.graph_multi import run_best_of_3, run_multi_agent  # noqa: E402
from app.orchestrator.loop import run_agent  # noqa: E402
from app.orchestrator.preflight import respond_contract  # noqa: E402
from app.tools.poi_search import load_city_pois, select_candidates  # noqa: E402

DATA_DIR = BACKEND / "data"
RESULTS_DIR = BACKEND / "results"
CONFIGS = ("g2", "g3", "m2", "bon3")


def chat_factory(llm: LLMClient, temperature: float):
    async def _chat(system: str, user: str, prompt_version: str) -> dict:
        started = time.time()
        result = await llm.chat(
            system=system,
            user=user,
            json_mode=True,
            temperature=temperature,
            thinking="disabled",
        )
        return {
            "content": result.content,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "latency_ms": int((time.time() - started) * 1000),
            "cache_hit": False,
        }

    return _chat


def run_g3(request: dict, pois: list[dict]) -> dict:
    city_pois = [poi for poi in pois if poi.get("city") == request.get("city")]
    poi_map = {poi["id"]: poi for poi in city_pois}
    starting = time.time()
    result = schedule(request, select_candidates(city_pois, request, limit=15), poi_map)
    itinerary = result["itinerary"]
    checks = run_all(itinerary, request, poi_map) if itinerary else []
    return {
        "itinerary": itinerary,
        "checks": checks,
        "status": "success" if checks and all(item["ok"] for item in checks) else "partial",
        "usage": {"prompt_tokens": 0, "completion_tokens": 0,
                  "latency_ms": int((time.time() - starting) * 1000), "calls": 0},
    }


async def eval_one_request(item: dict, pois_by_city: dict, chat, chat_bon3, semaphore) -> list[dict]:
    async with semaphore:
        request = item["request"]
        pois = pois_by_city[request["city"]]
        arms: list[tuple[str, dict]] = [
            ("g2", await run_agent(request, pois, config="g2", chat_fn=chat)),
            ("g3", run_g3(request, pois)),
            ("m2", await run_multi_agent(request, pois, chat)),
            ("bon3", await run_best_of_3(request, pois, chat_bon3)),
        ]
        rows = []
        for config, result in arms:
            itinerary = result.get("itinerary")
            checks = result.get("checks") or []
            hard_ok = bool(checks) and all(item["ok"] for item in checks)
            judge = await absolute_judge(request, itinerary, {poi["id"]: poi for poi in pois}, chat_fn=chat) if itinerary else {}
            usage = result.get("usage") or {}
            rows.append(
                {
                    "id": item["id"],
                    "split": item.get("split"),
                    "config": config,
                    "hard_ok": hard_ok,
                    "hard_checks": [{"check": c["check"], "ok": c["ok"]} for c in checks],
                    "judge_overall": judge.get("overall"),
                    "judge_scores": judge.get("scores"),
                    "judge_reason": judge.get("reason"),
                    "latency_ms": usage.get("latency_ms", 0),
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                    "itinerary": itinerary,
                    "arm_meta": {
                        "drafts": result.get("drafts"),
                        "arbitration": result.get("arbitration"),
                        "attempts": result.get("attempts"),
                    },
                }
            )
        print(f"  {item['id']} done", flush=True)
        return rows
        return rows


def summarize(rows: list[dict]) -> dict:
    summary = {}
    for config in CONFIGS:
        subset = [row for row in rows if row["config"] == config]
        judge_values = [row["judge_overall"] for row in subset if row["judge_overall"]]
        summary[config] = {
            "n": len(subset),
            "hard_ok": sum(1 for row in subset if row["hard_ok"]),
            "judge_mean": (sum(judge_values) / len(judge_values)) if judge_values else 0.0,
            "judge_n": len(judge_values),
            "judge_sd": statistics.pstdev(judge_values) if len(judge_values) > 1 else 0.0,
            "avg_latency_ms": (sum(row["latency_ms"] for row in subset) / len(subset)) if subset else 0.0,
            "avg_prompt_tokens": (sum(row["prompt_tokens"] for row in subset) / len(subset)) if subset else 0.0,
            "avg_completion_tokens": (sum(row["completion_tokens"] for row in subset) / len(subset)) if subset else 0.0,
        }
    return summary


def write_summary(summary: dict, pairwise: list[dict], contract_summary: dict) -> None:
    lines = ["# D6 多智能体 / Judge / 契约集摘要", ""]
    lines += [
        "| 配置 | n | hard 通过 | judge 均分 | judge sd | 平均延迟 | 平均输入 tokens | 平均输出 tokens |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for config in CONFIGS:
        data = summary[config]
        lines.append(
            f"| {config} | {data['n']} | {data['hard_ok']}/{data['n']} | {data['judge_mean']:.2f} | "
            f"{data['judge_sd']:.2f} | {data['avg_latency_ms'] / 1000:.1f}s | "
            f"{data['avg_prompt_tokens']:.0f} | {data['avg_completion_tokens']:.0f} |"
        )
    if pairwise:
        wins = sum(1 for item in pairwise if item["winner"] == "a")
        losses = sum(1 for item in pairwise if item["winner"] == "b")
        ties = sum(1 for item in pairwise if item["winner"] == "tie")
        consistent = sum(1 for item in pairwise if item["consistent"])
        lines += [
            "",
            f"## 配对比较（M2 vs best-of-3，n={len(pairwise)}）",
            "",
            f"- M2 胜 {wins} / best-of-3 胜 {losses} / 平 {ties}；换序一致率 {consistent}/{len(pairwise)}",
        ]
    lines += [
        "",
        "## 契约集",
        "",
        f"- 总通过：{contract_summary['passed']}/{contract_summary['total']}",
        f"- 分类型：{json.dumps(contract_summary['by_kind'], ensure_ascii=False)}",
        "",
        "> 说明：硬断言只覆盖结构约束；judge 为 LLM 1-5 分（次级指标，不作主结论）。",
        "",
    ]
    path = RESULTS_DIR / "d6_summary.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"摘要写入: {path}")


async def main() -> int:
    eval_items = load_requests(str(DATA_DIR / "requests" / "eval_set.jsonl"), split="test")[:10]
    contract_items = [json.loads(line) for line in (DATA_DIR / "requests" / "contracts.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    pois_by_city = {city: load_city_pois(city) for city in ("北京", "成都")}
    llm = LLMClient()
    chat = chat_factory(llm, 0.1)
    chat_bon3 = chat_factory(llm, 0.7)
    print(f"评测请求: {len(eval_items)} 条 test；契约: {len(contract_items)} 条")

    semaphore = asyncio.Semaphore(4)
    batches = await asyncio.gather(*(eval_one_request(item, pois_by_city, chat, chat_bon3, semaphore) for item in eval_items))
    rows = [row for batch in batches for row in batch]
    (RESULTS_DIR / "d6_ablation.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8"
    )
    summary = summarize(rows)
    print("\n=== 生成 + judge 摘要 ===")
    for config in CONFIGS:
        data = summary[config]
        print(f"{config}: hard {data['hard_ok']}/{data['n']} | judge {data['judge_mean']:.2f}±{data['judge_sd']:.2f} | "
              f"{data['avg_latency_ms'] / 1000:.1f}s | tokens {data['avg_prompt_tokens']:.0f}/{data['avg_completion_tokens']:.0f}")

    # 配对比较（前 10 条，M2 vs best-of-3，随机换序判两次）
    pairwise = []
    by_key = {(row["id"], row["config"]): row for row in rows}
    for item in eval_items[:10]:
        m2_row = by_key.get((item["id"], "m2"))
        bon3_row = by_key.get((item["id"], "bon3"))
        if not m2_row or not bon3_row or not m2_row.get("itinerary") or not bon3_row.get("itinerary"):
            continue
        pois = pois_by_city[item["request"]["city"]]
        comparison = await pairwise_judge(
            item["request"], m2_row["itinerary"], bon3_row["itinerary"], {poi["id"]: poi for poi in pois}, chat_fn=chat
        )
        pairwise.append({"id": item["id"], **comparison})
    print(f"配对比较: {len(pairwise)} 条")

    # 契约集
    contract_rows = []
    for contract in contract_items:
        request = contract["request"]
        city = request.get("city") or "北京"
        pois = pois_by_city.get(city, pois_by_city["北京"])
        response = await respond_contract(request, pois, chat_fn=chat)
        evaluated = contract_checks.evaluate(response, contract)
        contract_rows.append(
            {
                "id": contract["id"],
                "kind": contract["kind"],
                "ok": evaluated["ok"],
                "detail": evaluated["detail"],
                "message": response.get("message", ""),
                "response_status": response.get("status"),
            }
        )
    (RESULTS_DIR / "d6_contracts.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in contract_rows) + "\n", encoding="utf-8"
    )
    contract_summary = contract_checks.summarize(contract_rows)
    print("\n=== 契约集 ===")
    for row in contract_rows:
        print(f"  {row['id']} [{row['kind']}] -> {'PASS' if row['ok'] else 'FAIL'} | {row['response_status']}")
    print(f"契约通过: {contract_summary['passed']}/{contract_summary['total']} | by_kind: {contract_summary['by_kind']}")

    write_summary(summary, pairwise, contract_summary)
    (RESULTS_DIR / "d6_summary.json").write_text(
        json.dumps({"summary": summary, "contracts": contract_summary, "pairwise": pairwise}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
