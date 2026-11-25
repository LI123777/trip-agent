# -*- coding: utf-8 -*-
"""LLM Judge 校准脚本：支持独立模型 Rubric 评分、A/B 换序一致率检验，以及与人工标注的 Spearman/Kappa 校准。

用法：
    # 1) 已有 judge 与人工标注 JSONL，纯离线算校准指标
    python backend/scripts/calibrate_judge.py --judge-jsonl results/judge_scores.jsonl --human-jsonl data/requests/human_scores.jsonl

    # 2) 对评测结果在线跑独立 JUDGE_MODEL 评分（可配 --human-jsonl 同时校准）
    python backend/scripts/calibrate_judge.py --eval-jsonl results/fullcost_test.jsonl --config hybrid --limit 10
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import RESULTS_DIR, settings  # noqa: E402
from app.eval.judges import absolute_judge, build_judge_chat_fn, calibrate_against_human  # noqa: E402
from app.tools.poi_search import load_city_pois  # noqa: E402


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


async def _score_eval_rows(rows: list[dict], model: str | None) -> list[dict]:
    chat_fn = build_judge_chat_fn(model=model)
    poi_cache: dict[str, dict] = {}
    scored: list[dict] = []
    for row in rows:
        itinerary = row.get("itinerary")
        request = row.get("request") or {"city": (itinerary or {}).get("city")}
        city = str(request.get("city") or (itinerary or {}).get("city") or "")
        if not itinerary or not city:
            continue
        if city not in poi_cache:
            poi_cache[city] = {poi["id"]: poi for poi in load_city_pois(city)}
        verdict = await absolute_judge(request, itinerary, poi_cache[city], chat_fn=chat_fn)
        scored.append({"id": row["id"], "config": row.get("config"), **verdict})
    return scored


def write_calibration_report(metrics: dict, out_md: Path, *, judge_model: str) -> None:
    lines = [
        "# LLM Judge 校准报告",
        "",
        f"- 裁判模型：`{judge_model}`",
        f"- 校准样本数：`n = {metrics['n']}`",
        "",
        "| 指标 | 数值 | 参考目标 |",
        "|---|---|---|",
        f"| Spearman ρ | **{metrics['spearman_rho']:.4f}** | >= 0.65 |",
        f"| 线性加权 Cohen's κ | **{metrics['cohen_kappa_weighted']:.4f}** | >= 0.60 |",
        f"| 精确 Cohen's κ | {metrics['cohen_kappa_exact']:.4f} | — |",
        f"| ±1 分以内一致率 | {metrics['within_one_agreement']:.1%} | >= 85% |",
        f"| 完全一致率 | {metrics['exact_agreement']:.1%} | — |",
        f"| 平均绝对误差 (MAE) | {metrics['mae']:.3f} | <= 0.60 |",
    ]
    if metrics.get("pairwise_consistency") is not None:
        lines.append(f"| 成对换序一致率 | {metrics['pairwise_consistency']:.1%} | >= 80% |")
    lines.append("")
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines), encoding="utf-8")


async def main_async(args: argparse.Namespace) -> int:
    judge_rows: list[dict] = []
    if args.judge_jsonl:
        judge_rows = _read_jsonl(Path(args.judge_jsonl))
    elif args.eval_jsonl:
        rows = _read_jsonl(Path(args.eval_jsonl))
        if args.config:
            rows = [row for row in rows if row.get("config") == args.config]
        if args.limit:
            rows = rows[: args.limit]
        judge_rows = await _score_eval_rows(rows, args.judge_model)
        scored_path = RESULTS_DIR / "judge_rubric_scores.jsonl"
        scored_path.write_text(
            "\n".join(json.dumps(item, ensure_ascii=False) for item in judge_rows) + "\n",
            encoding="utf-8",
        )
        print(f"Judge 评分已写入: {scored_path} ({len(judge_rows)} 条)")

    if args.human_jsonl:
        human_rows = _read_jsonl(Path(args.human_jsonl))
        metrics = calibrate_against_human(judge_rows, human_rows)
        out_md = Path(args.out_md)
        out_json = Path(args.out_json)
        write_calibration_report(metrics, out_md, judge_model=args.judge_model or settings.judge_model)
        out_json.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"校准报告已写入: {out_md}")
        print(json.dumps(metrics, ensure_ascii=False, indent=2))
    else:
        overalls = [row["overall"] for row in judge_rows if row.get("overall")]
        mean = (sum(overalls) / len(overalls)) if overalls else 0.0
        print(f"完成 {len(judge_rows)} 条 Rubric 评分，均分={mean:.2f}（传入 --human-jsonl 可输出 Spearman/Kappa 校准报告）")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="LLM Judge Rubric 评分与人工校准工具")
    parser.add_argument("--judge-jsonl", default="")
    parser.add_argument("--human-jsonl", default="")
    parser.add_argument("--eval-jsonl", default="")
    parser.add_argument("--config", default="")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--judge-model", default="")
    parser.add_argument("--out-md", default=str(RESULTS_DIR / "judge_calibration.md"))
    parser.add_argument("--out-json", default=str(RESULTS_DIR / "judge_calibration.json"))
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
