# -*- coding: utf-8 -*-
"""V1 截图评测：10 张自造截图 -> GLM-4V-Flash 抽取 -> 字段/证据/幻觉/澄清/端到端指标。

产出：
- backend/results/vision_eval.jsonl
- backend/results/vision_eval.md

用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/run_vision_eval.py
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

from app.checks.itinerary import run_all  # noqa: E402
from app.config import settings  # noqa: E402
from app.intake.vision import extract_from_images  # noqa: E402
from app.intake.vision_eval import (  # noqa: E402
    canonical_request,
    evidence_grounded,
    field_accuracy,
    hallucination_rate,
    normalize_value,
)
from app.optimizer.cpsat_scheduler import schedule  # noqa: E402
from app.tools.poi_search import load_city_pois, select_candidates  # noqa: E402

DATA_DIR = BACKEND / "data"
RESULTS_DIR = BACKEND / "results"
VISION_EVAL_DIR = DATA_DIR / "vision_eval"
FIELDS = ("city", "days", "budget_cny", "dates")


def e2e_for_request(request: dict) -> dict:
    city = request.get("city")
    if not city:
        return {"ok": False, "reason": "missing_city"}
    pois = load_city_pois(city)
    if len(pois) < 10:
        return {"ok": False, "reason": "no_poi_data"}
    poi_map = {poi["id"]: poi for poi in pois}
    result = schedule(request, select_candidates(pois, request, limit=15), poi_map)
    itinerary = result["itinerary"]
    checks = run_all(itinerary, request, poi_map) if itinerary else []
    return {
        "ok": bool(checks) and all(item["ok"] for item in checks),
        "failed_checks": [item["check"] for item in checks if not item["ok"]],
        "spots": sum(len(day.get("spots", [])) for day in (itinerary or {}).get("days", [])),
    }


async def main() -> int:
    labels_path = VISION_EVAL_DIR / "labels.jsonl"
    if not labels_path.exists():
        print("缺少 labels，请先运行 scripts/make_vision_eval.py")
        return 1
    labels = [json.loads(line) for line in labels_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    records = []
    for label in labels:
        image_path = VISION_EVAL_DIR / label["image"]
        try:
            result = await extract_from_images([image_path])
        except Exception as exc:  # noqa: BLE001
            records.append({"id": label["id"], "error": f"{type(exc).__name__}: {exc}"})
            print(f"{label['id']}: ERROR {exc}")
            continue
        request = result.get("request") or {}
        extraction = result.get("extraction") or {}
        meta = result.get("meta") or {}
        evidence = result.get("evidence") or {}

        accuracy = field_accuracy(label["expected"], request)
        field_scores = {field: accuracy[field] for field in FIELDS if accuracy[field] is not None}
        interest_f1 = accuracy["interests"]
        constraint_f1 = accuracy["constraints"]
        grounded = {field: evidence_grounded(value, label["source_text"]) for field, value in evidence.items()}
        evidence_rate = (sum(1 for value in grounded.values() if value) / len(grounded)) if grounded else 0.0
        hallucination = hallucination_rate(label, extraction)
        clarification_ok = bool(meta.get("need_clarification")) == bool(label.get("expected_clarification"))
        canonical = canonical_request(request) if request else None
        e2e = e2e_for_request(canonical) if canonical else {"ok": False, "reason": "no_request"}
        text_baseline = e2e_for_request(
            {
                "city": label["expected"]["city"],
                "days": label["expected"]["days"],
                "budget_cny": label["expected"]["budget_cny"],
                "interests": label["expected"]["interests"],
                "constraints": [{"text": text, "kind": "soft"} for text in label["expected"]["constraints"]],
            }
        ) if label["expected"]["city"] else {"ok": False, "reason": "no_expected_city"}

        record = {
            "id": label["id"],
            "request": request,
            "canonical_request": canonical,
            "meta": meta,
            "field_scores": field_scores,
            "macro_field_accuracy": round(
                sum(accuracy[field] for field in FIELDS) / len(FIELDS), 4
            ),
            "interests_f1": round(interest_f1, 4),
            "constraints_f1": round(constraint_f1, 4),
            "evidence_rate": round(evidence_rate, 4),
            "grounded": grounded,
            "hallucination_rate": round(hallucination, 4) if hallucination is not None else None,
            "clarification_ok": clarification_ok,
            "e2e": e2e,
            "text_baseline": text_baseline,
            "raw": result.get("raw", "")[:500],
        }
        records.append(record)
        print(
            f"{label['id']}: city={accuracy['city']:.0f} days={accuracy['days']:.0f} "
            f"budget={accuracy['budget_cny']:.0f} interests_f1={interest_f1:.2f} "
            f"evidence={record['evidence_rate']:.2f} clarify={clarification_ok} "
            f"e2e={e2e.get('ok')} text={text_baseline.get('ok')}"
        )

    valid = [record for record in records if "error" not in record]
    n = len(valid)
    active_model = settings.vision_model or settings.model_name
    summary = {
        "n": n,
        "macro_field_accuracy": round(sum(record["macro_field_accuracy"] for record in valid) / n, 4) if n else 0.0,
        "field_accuracy": {
            field: round(sum(record["field_scores"][field] for record in valid) / n, 4) for field in FIELDS
        } if n else {},
        "interests_f1": round(sum(record["interests_f1"] for record in valid) / n, 4) if n else 0.0,
        "constraints_f1": round(sum(record["constraints_f1"] for record in valid) / n, 4) if n else 0.0,
        "evidence_rate": round(sum(record["evidence_rate"] for record in valid) / n, 4) if n else 0.0,
        "hallucination_rate": round(
            sum(record["hallucination_rate"] for record in valid if record["hallucination_rate"] is not None)
            / max(1, sum(1 for record in valid if record["hallucination_rate"] is not None)), 4
        ),
        "clarification_accuracy": round(sum(1 for record in valid if record["clarification_ok"]) / n, 4) if n else 0.0,
        "e2e_pass": sum(1 for record in valid if record["e2e"].get("ok")),
        "e2e_available": sum(1 for record in valid if record["e2e"].get("reason") != "no_poi_data"),
        "text_baseline_pass": sum(1 for record in valid if record["text_baseline"].get("ok")),
        "text_baseline_available": sum(1 for record in valid if record["text_baseline"].get("reason") != "no_poi_data"),
        "model": active_model,
    }

    (RESULTS_DIR / "vision_eval.jsonl").write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n", encoding="utf-8"
    )
    lines = [
        f"# V1 截图评测（10 张自造截图，{active_model}）",
        "",
        f"- n = {summary['n']}",
        f"- 字段 macro accuracy：{summary['macro_field_accuracy']:.3f}（city/days/budget/dates 平均）",
        f"- 兴趣 F1：{summary['interests_f1']:.3f}；约束 F1：{summary['constraints_f1']:.3f}",
        f"- 证据定位率：{summary['evidence_rate']:.3f}",
        f"- 幻觉率（absent 字段被编造）：{summary['hallucination_rate']:.3f}",
        f"- 澄清判定正确率：{summary['clarification_accuracy']:.3f}",
        f"- 端到端 G3（截图抽取 → 规划）硬断言通过：{summary['e2e_pass']}/{summary['e2e_available']}",
        f"- 文本基线（同一需求直接给文本）硬断言通过：{summary['text_baseline_pass']}/{summary['text_baseline_available']}",
        "",
        "> 字段指标先把 VLM 输出规范化（英文/长句 → 标准兴趣/约束词表）再比对；端到端用规范化后的 request。",
        "> 说明：截图抽取只影响输入，最终可行性仍由 8 类断言 + CP-SAT 决定。",
        "",
        "| 截图 | city | days | budget | dates | 兴趣F1 | 约束F1 | 证据率 | 澄清 | e2e |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for record in records:
        if "error" in record:
            lines.append(f"| {record['id']} | - | - | - | - | - | - | - | - | ERROR |")
            continue
        scores = record["field_scores"]
        lines.append(
            f"| {record['id']} | {scores['city']:.0f} | {scores['days']:.0f} | {scores['budget_cny']:.0f} | "
            f"{scores['dates']:.0f} | {record['interests_f1']:.2f} | {record['constraints_f1']:.2f} | "
            f"{record['evidence_rate']:.2f} | {'✅' if record['clarification_ok'] else '❌'} | "
            f"{'✅' if record['e2e'].get('ok') else '❌'} |"
        )
    (RESULTS_DIR / "vision_eval.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\n=== 汇总 ===")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    print(f"\n写入: {RESULTS_DIR / 'vision_eval.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
